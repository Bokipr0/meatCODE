#!/usr/bin/env python3
# Last updated: 2026-12-03 UTC · Claude (Fable 5.2, graph audit session) · first version: copies the whole LightRAG file workspace into LightRAG's own Postgres tables and proves, record by record, that nothing was lost. Reads files only; never changes them.
"""Copy the LightRAG workspace (files on the disk) into Postgres (Neon), with a full comparison afterwards.

What is copied, and how:
  7 key-value stores   kv_store_<name>.json                 -> LightRAG's PGKVStorage tables
  document statuses    kv_store_doc_status.json             -> PGDocStatusStorage
  the graph            graph_chunk_entity_relation.graphml  -> PGTableGraphStorage (plain tables, no extension)
  3 vector stores      rebuilt from the copied graph and passages with LightRAG's own rebuild functions and
                       the service's own embedding settings (same model, so the same vector space)

The target is written only through LightRAG's own storage classes, so the tables are exactly the ones the
server creates and reads. The source files are opened read-only and fingerprinted before and after: if LightRAG
wrote to them while the copy ran, the run says so and must be repeated.

  python3 kg_to_postgres.py            compare only (creates empty tables if missing; writes no data)
  python3 kg_to_postgres.py --apply    copy, rebuild vectors, then compare
  python3 kg_to_postgres.py --apply --skip-vectors    copy without the (slow) vector rebuild

Needs POSTGRES_HOST / PORT / USER / PASSWORD / DATABASE (+ POSTGRES_SSL_MODE=require for Neon) and the
service's EMBEDDING_* settings. Writes <WORKING_DIR>/../migration-report.json and ends with one line:
MIGRATION RESULT: COMPLETE | INCOMPLETE. Safe to run again: every write is an upsert.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path

KV_STORES = ["full_docs", "text_chunks", "full_entities", "full_relations", "entity_chunks", "relation_chunks",
             "llm_response_cache"]
GRAPH_FILE = "graph_chunk_entity_relation.graphml"
# Bookkeeping the database stamps itself; everything else must come back identical.
OWN_STAMPS = {"create_time", "update_time", "_id", "id", "workspace"}
BATCH = 200


def log(text: str) -> None:
    print(f"[kg-to-postgres] {text}", flush=True)


def fingerprint(folder: Path) -> dict:
    """Size and modification time of every source file: changes mean LightRAG wrote during the copy."""
    return {p.name: [p.stat().st_size, int(p.stat().st_mtime)] for p in sorted(folder.iterdir())
            if p.is_file() and (p.name.startswith("kv_store_") or p.name == GRAPH_FILE)}


def load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    with path.open(encoding="utf-8") as f:
        data = json.load(f)
    return data if isinstance(data, dict) else {}


def canonical(value):
    """Order-independent, type-tolerant form for comparing a record before and after the database round trip."""
    if isinstance(value, dict):
        return {str(k): canonical(v) for k, v in sorted(value.items()) if k not in OWN_STAMPS and v not in (None, "", [], {})}
    if isinstance(value, (list, tuple)):
        return [canonical(v) for v in value]
    if isinstance(value, str):
        text = value.strip()
        if text[:1] in "[{" and text[-1:] in "]}":            # a list or mapping the database returns as JSON text
            try:
                return canonical(json.loads(text))
            except ValueError:
                return value
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


def digest(value) -> str:
    return hashlib.sha256(json.dumps(canonical(value), sort_keys=True, ensure_ascii=False, default=str).encode()).hexdigest()


def field_differences(source: dict, stored: dict | None) -> list[str]:
    if stored is None:
        return ["<record missing>"]
    a, b = canonical(source), canonical(stored)
    if not isinstance(a, dict) or not isinstance(b, dict):
        return [] if a == b else ["<value>"]
    return sorted(k for k in a if a.get(k) != b.get(k))


# ---------------------------------------------------------------- target storages (LightRAG's own classes)
class Target:
    def __init__(self, fake_embedding: bool):
        from lightrag.kg.factory import get_storage_class
        from lightrag.namespace import NameSpace
        from lightrag.tools.rebuild_vdb import RebuildTool
        tool = RebuildTool()
        tool.storage_names = {"graph": "PGTableGraphStorage", "vector": "PGVectorStorage", "kv": "PGKVStorage"}
        if fake_embedding:                                     # tests only: no embedding service in reach
            import numpy as np
            from lightrag.utils import EmbeddingFunc
            dim = int(os.environ.get("EMBEDDING_DIM", "1024"))

            async def fake(texts, **_):
                out = np.zeros((len(texts), dim), dtype=np.float32)
                for i, t in enumerate(texts):
                    seed = int.from_bytes(hashlib.sha256(t.encode()).digest()[:8], "big")
                    out[i] = np.random.default_rng(seed).standard_normal(dim)
                return out
            tool.embedding_func = EmbeddingFunc(embedding_dim=dim, func=fake, max_token_size=8192,
                                                model_name=os.environ.get("EMBEDDING_MODEL", "BAAI/bge-m3"))
        else:
            tool.embedding_func = tool.build_embedding_func()
            if tool.embedding_func is None:
                raise SystemExit("the embedding settings could not be loaded; nothing was changed")
        self.config = tool.build_global_config()
        self.embedding = tool.embedding_func
        workspace = os.getenv("WORKSPACE", "")
        common = dict(workspace=workspace, global_config=self.config, embedding_func=self.embedding)
        kv, vec = get_storage_class("PGKVStorage"), get_storage_class("PGVectorStorage")
        self.kv = {name: kv(namespace=name, **common) for name in KV_STORES}
        self.doc_status = get_storage_class("PGDocStatusStorage")(namespace=NameSpace.DOC_STATUS, **common)
        self.graph = get_storage_class("PGTableGraphStorage")(namespace=NameSpace.GRAPH_STORE_CHUNK_ENTITY_RELATION, **common)
        self.entities = vec(namespace=NameSpace.VECTOR_STORE_ENTITIES, meta_fields={"entity_name", "source_id", "content", "file_path"}, **common)
        self.relations = vec(namespace=NameSpace.VECTOR_STORE_RELATIONSHIPS, meta_fields={"src_id", "tgt_id", "source_id", "content", "file_path"}, **common)
        self.chunks = vec(namespace=NameSpace.VECTOR_STORE_CHUNKS, meta_fields={"full_doc_id", "content", "file_path"}, **common)

    def everything(self):
        return [*self.kv.values(), self.doc_status, self.graph, self.entities, self.relations, self.chunks]

    async def open(self):
        from lightrag.kg.shared_storage import initialize_share_data
        initialize_share_data()
        for storage in self.everything():
            await storage.initialize()

    async def close(self):
        for storage in self.everything():
            try:
                await storage.finalize()
            except Exception:      # noqa: BLE001 - closing must never hide the result
                pass


async def table_ids(storage) -> set[str]:
    from lightrag.kg.postgres_impl import namespace_to_table_name
    table = getattr(storage, "table_name", None) or namespace_to_table_name(storage.namespace)   # vector tables carry the model name
    rows = await storage.db.query(f"SELECT id FROM {table} WHERE workspace = $1",
                                  [storage.workspace], multirows=True)
    return {r["id"] for r in (rows or [])}


async def read_back(storage, ids: list[str]) -> dict:
    out = {}
    for start in range(0, len(ids), BATCH):
        part = ids[start:start + BATCH]
        for key, value in zip(part, await storage.get_by_ids(part)):
            out[key] = value
    return out


async def copy_and_compare(name: str, source: dict, storage, apply: bool) -> dict:
    """One key-value or status store: upsert in batches, then read every record back and compare."""
    keys = sorted(source)
    if apply:
        for start in range(0, len(keys), BATCH):
            await storage.upsert({k: source[k] for k in keys[start:start + BATCH]})
        await storage.index_done_callback()
    present = await table_ids(storage)
    stored = await read_back(storage, [k for k in keys if k in present])
    differing, fields = [], {}
    for k in keys:
        if k in present:
            diff = field_differences(source[k], stored.get(k))
            if diff:
                differing.append(k)
                for f in diff:
                    fields[f] = fields.get(f, 0) + 1
    missing = [k for k in keys if k not in present]
    result = {"store": name, "source": len(keys), "in_postgres": len(present & set(keys)), "missing": len(missing),
              "different": len(differing), "extra_in_postgres": len(present - set(keys)),
              "fields_that_differ": fields, "examples": (missing + differing)[:5]}
    result["complete"] = not missing and not differing
    log(f"{name}: {result['in_postgres']} of {result['source']} records in Postgres, {result['missing']} missing, "
        f"{result['different']} different" + (f" {fields}" if fields else ""))
    return result


def read_graph(path: Path):
    import networkx as nx
    graph = nx.read_graphml(path)
    nodes = [(str(n), {k: v for k, v in data.items()}) for n, data in graph.nodes(data=True)]
    edges = [(str(u), str(v), dict(data)) for u, v, data in graph.edges(data=True)]
    return nodes, edges


async def copy_graph(nodes, edges, graph, apply: bool) -> dict:
    if apply:
        for start in range(0, len(nodes), 500):
            await graph.upsert_nodes_batch(nodes[start:start + 500])
        for start in range(0, len(edges), 500):
            await graph.upsert_edges_batch(edges[start:start + 500])
        await graph.index_done_callback()
    stored_nodes = {str(n.get("id") or n.get("entity_id")): n for n in await graph.get_all_nodes()}
    stored_edges = {}
    for e in await graph.get_all_edges():
        stored_edges[tuple(sorted((str(e["source"]), str(e["target"]))))] = e
    skip = {"id", "source", "target"}
    strip = lambda d: {k: v for k, v in d.items() if k not in skip}       # noqa: E731
    bad_nodes = [n for n, data in nodes if n not in stored_nodes or digest(strip(data)) != digest(strip(stored_nodes[n]))]
    source_edges = {tuple(sorted((u, v))): data for u, v, data in edges}
    bad_edges = [k for k, data in source_edges.items() if k not in stored_edges or digest(strip(data)) != digest(strip(stored_edges[k]))]
    result = {"store": "graph", "source_entities": len(nodes), "entities_in_postgres": len(stored_nodes),
              "entities_missing_or_different": len(bad_nodes), "source_relations": len(source_edges),
              "relations_in_postgres": len(stored_edges), "relations_missing_or_different": len(bad_edges),
              "extra_entities": len(set(stored_nodes) - {n for n, _ in nodes}),
              "extra_relations": len(set(stored_edges) - set(source_edges)),
              "examples": bad_nodes[:3] + [" <-> ".join(k) for k in bad_edges[:3]]}
    result["complete"] = not bad_nodes and not bad_edges
    log(f"graph: {len(stored_nodes)} of {len(nodes)} entities and {len(stored_edges)} of {len(source_edges)} relations "
        f"in Postgres; {len(bad_nodes)} entities and {len(bad_edges)} relations missing or different")
    return result


async def vectors(target: Target, passages: int, entities: int, relations: int, apply: bool) -> dict:
    from lightrag.tools.rebuild_vdb import (check_vdb_consistency, rebuild_chunks_vdb, rebuild_entities_vdb,
                                            rebuild_relationships_vdb)
    failed = []
    if apply:
        jobs = (("entity", lambda: rebuild_entities_vdb(target.graph, target.entities, target.config)),
                ("relation", lambda: rebuild_relationships_vdb(target.graph, target.relations, target.config)),
                ("passage", lambda: rebuild_chunks_vdb(target.kv["text_chunks"], target.chunks)))
        for label, job in jobs:
            started = time.time()
            stats = await job()
            log(f"{label} vectors rebuilt in {time.time() - started:.0f}s: "
                f"{json.dumps({k: v for k, v in stats.items() if isinstance(v, (int, str))})}")
            if stats.get("errors") or stats.get("failed_batches"):
                failed.append(label)
                log(f"WARNING: the {label} vector rebuild reported {stats.get('failed_batches')} failed batch(es)")
    report = await check_vdb_consistency(target.graph, target.entities, target.relations)
    counts = {"entity": len(await table_ids(target.entities)), "relation": len(await table_ids(target.relations)),
              "passage": len(await table_ids(target.chunks))}
    missing = {"entities": report.get("missing_entities", 0), "relations": report.get("missing_relations", 0)}
    result = {"store": "vectors", "vectors_in_postgres": counts, "expected": {"entity": entities, "relation": relations,
              "passage": passages}, "graph_records_without_a_vector": missing,
              "rebuilds_with_errors": failed}
    result["complete"] = (counts["entity"] >= entities and counts["relation"] >= relations and counts["passage"] >= passages
                          and not any(missing.values()) and not failed and bool(report.get("consistent")))
    log(f"vectors: {counts} (expected {result['expected']}); without a vector: {missing}")
    return result


async def run(args) -> bool:
    folder = Path(os.environ.get("WORKING_DIR", "/app/data/rag_storage"))
    if os.environ.get("WORKSPACE"):
        folder = folder / os.environ["WORKSPACE"]
    if not (folder / GRAPH_FILE).exists():
        raise SystemExit(f"no graph file in {folder}; nothing was changed")
    before = fingerprint(folder)
    log(f"source: {folder} ({len(before)} files). Mode: {'COPY + compare' if args.apply else 'compare only'}")
    target = Target(args.fake_embedding)
    await target.open()
    results = []
    try:
        counts = {}
        for name in KV_STORES:
            data = load_json(folder / f"kv_store_{name}.json")
            counts[name] = len(data)
            results.append(await copy_and_compare(name, data, target.kv[name], args.apply))
            del data
        status = load_json(folder / "kv_store_doc_status.json")
        results.append(await copy_and_compare("doc_status", status, target.doc_status, args.apply))
        nodes, edges = read_graph(folder / GRAPH_FILE)
        results.append(await copy_graph(nodes, edges, target.graph, args.apply))
        relations = len({tuple(sorted((u, v))) for u, v, _ in edges})
        if not args.skip_vectors:
            results.append(await vectors(target, counts["text_chunks"], len(nodes), relations, args.apply))
    finally:
        await target.close()
    after = fingerprint(folder)
    unchanged = before == after
    complete = all(r["complete"] for r in results) and unchanged and not args.skip_vectors
    report = {"finished": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "mode": "apply" if args.apply else "check",
              "source_unchanged_during_run": unchanged, "source_fingerprint": after, "stores": results,
              "vectors_checked": not args.skip_vectors, "embedding": "TEST STAND-IN" if args.fake_embedding else "service settings",
              "complete": complete}
    out = folder.parent / "migration-report.json"
    try:
        out.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    except OSError as error:
        log(f"could not write the report file ({error})")
    if not unchanged:
        log("the source files changed while this ran (LightRAG was writing): run it again while the queue is paused")
    log("MIGRATION RESULT: " + ("COMPLETE: every record, entity, relation and vector is in Postgres and matches the files"
                                if complete else "INCOMPLETE: see the lines above and " + str(out)))
    return complete


def ready() -> bool:
    """For the start script: is there a COMPLETE copy made from exactly the files on the disk now? No database access."""
    folder = Path(os.environ.get("WORKING_DIR", "/app/data/rag_storage"))
    if os.environ.get("WORKSPACE"):
        folder = folder / os.environ["WORKSPACE"]
    try:
        report = json.loads((folder.parent / "migration-report.json").read_text())
    except (OSError, ValueError):
        log("not ready: no migration report on the disk")
        return False
    if not report.get("complete") or report.get("mode") != "apply" or report.get("embedding") != "service settings":
        log("not ready: the last migration run was not a complete copy")
        return False
    if report.get("source_fingerprint") != json.loads(json.dumps(fingerprint(folder))):
        log("not ready: the files changed after the copy was made (papers were added or edited); run the copy again")
        return False
    log(f"ready: complete copy from {report.get('finished')}, files unchanged since")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--skip-vectors", action="store_true")
    parser.add_argument("--fake-embedding", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--ready", action="store_true", help="exit 0 only if a complete copy of the current files exists")
    args = parser.parse_args()
    if args.ready:
        raise SystemExit(0 if ready() else 1)
    sys.argv = sys.argv[:1]                # LightRAG's own settings parser must not see these options
    for name in ("POSTGRES_HOST", "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DATABASE"):
        if not os.environ.get(name):
            raise SystemExit(f"{name} is not set; nothing was changed")
    ok = asyncio.run(run(args))
    raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
