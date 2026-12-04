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
    """Size and content hash of every source file. Content, not modification time: LightRAG may re-save an
    unchanged file when it stops or starts, and that must not make a finished copy look out of date."""
    out = {}
    for p in sorted(folder.iterdir()):
        if p.is_file() and (p.name.startswith("kv_store_") or p.name == GRAPH_FILE):
            h = hashlib.sha256()
            with p.open("rb") as f:
                for block in iter(lambda: f.read(1 << 20), b""):
                    h.update(block)
            out[p.name] = [p.stat().st_size, h.hexdigest()]
    return out


def iter_records(path: Path, block: int = 1 << 20):
    """Yield (id, record) from a store file ({"id": {...}, ...}) without loading the file: memory stays at the
    size of one record. The model-answer cache is tens of megabytes; loading it whole next to the running server
    ran the 2 GB instance out of memory on the first live attempt (2026-12-03)."""
    if not path.exists():
        return
    decoder = json.JSONDecoder()
    with path.open(encoding="utf-8") as f:
        buffer, pos, started = f.read(block), 0, False
        while True:
            while pos < len(buffer) and buffer[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(buffer):
                more = f.read(block)
                if not more:
                    return
                buffer, pos = more, 0
                continue
            if not started:
                if buffer[pos] != "{":
                    raise ValueError(f"{path.name} is not a JSON object")
                started, pos = True, pos + 1
                continue
            if buffer[pos] == "}":
                return
            while True:                                   # one "id": value pair; read more of the file until it parses
                try:
                    key, end = decoder.raw_decode(buffer, pos)
                    colon = end
                    while buffer[colon] in " \t\r\n":
                        colon += 1
                    if buffer[colon] != ":":
                        raise ValueError(f"{path.name}: expected ':' after a key")
                    start = colon + 1
                    while buffer[start] in " \t\r\n":
                        start += 1
                    value, end = decoder.raw_decode(buffer, start)
                    after = end
                    while buffer[after] in " \t\r\n":   # IndexError = the block ends here: read on
                        after += 1
                    if buffer[after] not in ",}":         # a number cut in half by the block boundary
                        raise IndexError
                    break
                except (json.JSONDecodeError, IndexError):
                    more = f.read(block)
                    if not more:
                        raise ValueError(f"{path.name} ends in the middle of a record") from None
                    buffer, pos = buffer[pos:] + more, 0
            yield key, value
            buffer, pos = buffer[end:], 0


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
                if os.environ.get("KG_TEST_FORBID_EMBEDDING"):
                    raise RuntimeError("the embedding service was called although every vector should be reused")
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
        # Vectors are REUSED from LightRAG's own vector files wherever the text is unchanged; the embedding service
        # is called only for texts that have no stored vector. Re-embedding all 50,000 texts in one go hit the
        # service's rate limit (copy 8, 3 Dec: "RateLimitError", 9 failed batches) and is not needed.
        self.real_embedding = tool.embedding_func
        self.reuse = {"index": {}, "matrix": None, "reused": 0, "embedded": 0}
        from lightrag.utils import EmbeddingFunc as _EmbeddingFunc
        real, reuse = self.real_embedding, self.reuse

        async def reuse_or_embed(texts, **_):
            import numpy as np
            out = np.zeros((len(texts), real.embedding_dim), dtype=np.float32)
            missing = []
            for i, text in enumerate(texts):
                row = reuse["index"].get(hashlib.sha1(text.encode("utf-8")).digest())
                if row is None:
                    missing.append(i)
                else:
                    out[i] = reuse["matrix"][row]
            for start in range(0, len(missing), 16):                     # small, polite batches with back-off
                part = missing[start:start + 16]
                for attempt, pause in enumerate((0, 10, 20, 40, 60, 90)):
                    if pause:
                        await asyncio.sleep(pause)
                    try:
                        out[part] = await real([texts[i] for i in part])
                        break
                    except Exception as error:      # noqa: BLE001 - rate limits and timeouts are retried
                        if attempt == 5:
                            raise
                        log(f"embedding service: {type(error).__name__}; retrying")
            reuse["reused"] += len(texts) - len(missing)
            reuse["embedded"] += len(missing)
            return out
        tool.embedding_func = _EmbeddingFunc(embedding_dim=real.embedding_dim, func=reuse_or_embed,
                                             max_token_size=getattr(real, "max_token_size", None),
                                             model_name=getattr(real, "model_name", None))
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


async def copy_and_compare(name: str, path: Path, storage, apply: bool) -> dict:
    """One key-value or status store, in small batches: upsert, read the same records back, compare. Nothing but
    the current batch and the list of ids is held in memory."""
    seen, missing, differing, fields = [], [], [], {}

    async def flush(batch: dict):
        if not batch:
            return
        if apply:
            await storage.upsert(batch)
            await storage.index_done_callback()
        keys = list(batch)
        for key, stored in zip(keys, await storage.get_by_ids(keys)):
            if stored is None:
                missing.append(key)
                continue
            diff = field_differences(batch[key], stored)
            if diff:
                differing.append(key)
                for f in diff:
                    fields[f] = fields.get(f, 0) + 1

    batch, size = {}, 0
    for key, record in iter_records(path):
        if not isinstance(record, dict):
            continue
        seen.append(key)
        batch[key] = record
        size += len(json.dumps(record, ensure_ascii=False))
        if len(batch) >= BATCH or size >= 4_000_000:
            await flush(batch)
            batch, size = {}, 0
    await flush(batch)
    # Records the files no longer hold (an entity merged away, a paper deleted) must leave Postgres too,
    # otherwise a second copy after any clean-up would keep what the clean-up removed.
    stale = sorted(await table_ids(storage) - set(seen))
    if apply and stale:
        for start in range(0, len(stale), BATCH):
            await storage.delete(stale[start:start + BATCH])
        await storage.index_done_callback()
        log(f"{name}: removed {len(stale)} records that are no longer in the files")
        stale = sorted(await table_ids(storage) - set(seen))
    extra = len(stale)
    result = {"store": name, "source": len(seen), "in_postgres": len(seen) - len(missing), "missing": len(missing),
              "different": len(differing), "extra_in_postgres": extra, "fields_that_differ": fields,
              "examples": (missing + differing)[:5]}
    result["complete"] = not missing and not differing and not extra
    log(f"{name}: {result['in_postgres']} of {result['source']} records in Postgres, {result['missing']} missing, "
        f"{result['different']} different, {extra} extra" + (f" {fields}" if fields else ""))
    return result


def read_graph(path: Path):
    """Entities and relations straight from the GraphML file, streamed (no graph object is built)."""
    import xml.etree.ElementTree as ET
    ns = "{http://graphml.graphdrawing.org/xmlns}"
    keys, nodes, edges = {}, [], []

    def data(el):
        out = {}
        for d in el.findall(ns + "data"):
            name, kind = keys.get(d.get("key"), (d.get("key"), "string"))
            text = d.text or ""
            out[name] = float(text) if kind in ("double", "float") and text else (int(text) if kind in ("int", "long") and text else text)
        return out
    for _, el in ET.iterparse(path, events=("end",)):
        if el.tag == ns + "key":
            keys[el.get("id")] = (el.get("attr.name"), el.get("attr.type"))
        elif el.tag == ns + "node":
            nodes.append((el.get("id"), data(el)))
            el.clear()
        elif el.tag == ns + "edge":
            edges.append((el.get("source"), el.get("target"), data(el)))
            el.clear()
    return nodes, edges


async def copy_graph(nodes, edges, graph, apply: bool) -> dict:
    if apply:
        for start in range(0, len(nodes), 500):
            await graph.upsert_nodes_batch(nodes[start:start + 500])
        for start in range(0, len(edges), 500):
            await graph.upsert_edges_batch(edges[start:start + 500])
        await graph.index_done_callback()

    async def stored():
        nodes_now = {str(n.get("id") or n.get("entity_id")): n for n in await graph.get_all_nodes()}
        edges_now = {}
        for e in await graph.get_all_edges():
            edges_now[tuple(sorted((str(e["source"]), str(e["target"]))))] = e
        return nodes_now, edges_now
    stored_nodes, stored_edges = await stored()
    wanted_nodes = {n for n, _ in nodes}
    wanted_edges = {tuple(sorted((u, v))) for u, v, _ in edges}
    stale_edges, stale_nodes = sorted(set(stored_edges) - wanted_edges), sorted(set(stored_nodes) - wanted_nodes)
    if apply and (stale_edges or stale_nodes):          # merged-away or removed since the last copy
        for start in range(0, len(stale_edges), 500):
            await graph.remove_edges(stale_edges[start:start + 500])
        for start in range(0, len(stale_nodes), 500):
            await graph.remove_nodes(stale_nodes[start:start + 500])
        await graph.index_done_callback()
        log(f"graph: removed {len(stale_nodes)} entities and {len(stale_edges)} relations that are no longer in the files")
        stored_nodes, stored_edges = await stored()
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
    result["complete"] = (not bad_nodes and not bad_edges and not result["extra_entities"] and not result["extra_relations"])
    log(f"graph: {len(stored_nodes) - result['extra_entities']} of {len(nodes)} entities and "
        f"{len(stored_edges) - result['extra_relations']} of {len(source_edges)} relations in Postgres; {len(bad_nodes)} entities and "
        f"{len(bad_edges)} relations missing or different; {result['extra_entities']} + {result['extra_relations']} extra")
    return result


def iter_array_after(path: Path, marker: str, block: int = 1 << 20):
    """Yield the elements of the JSON array that follows `marker` near the start of the file, one at a time."""
    decoder = json.JSONDecoder()
    with path.open(encoding="utf-8") as f:
        buffer = f.read(block)
        start = buffer.find(marker)
        if start < 0:
            raise ValueError(f"{path.name}: no {marker!r} near the start")
        buffer, pos = buffer[start + len(marker):], 0
        while True:
            while pos < len(buffer) and buffer[pos] in " \t\r\n,":
                pos += 1
            if pos >= len(buffer):
                more = f.read(block)
                if not more:
                    raise ValueError(f"{path.name} ends inside the array")
                buffer, pos = more, 0
                continue
            if buffer[pos] == "]":
                return
            while True:
                try:
                    value, end = decoder.raw_decode(buffer, pos)
                    after = end
                    while buffer[after] in " \t\r\n":
                        after += 1
                    if buffer[after] not in ",]":
                        raise IndexError
                    break
                except (json.JSONDecodeError, IndexError):
                    more = f.read(block)
                    if not more:
                        raise ValueError(f"{path.name} ends in the middle of a record") from None
                    buffer, pos = buffer[pos:] + more, 0
            yield value
            buffer, pos = buffer[end:], 0


def stored_vectors(path: Path):
    """LightRAG's file vector store: {text hash: row}, and the matrix of vectors (rows in the order of its records).
    Read as a stream: only the hashes and the matrix itself are held, never the whole file."""
    import base64
    import mmap
    import re
    import numpy as np
    if not path.exists():
        return {}, None
    with path.open("rb") as f:
        head = f.read(200).decode("utf-8", "replace")
        found = re.search(r'"embedding_dim":\s*(\d+)', head)
        if not found:
            raise ValueError(f"{path.name}: no embedding_dim")
        dim = int(found.group(1))
        with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as view:
            marker = b'], "matrix": "'
            start = view.rfind(marker)
            end = view.rfind(b'"')
            if start < 0 or end <= start:
                raise ValueError(f"{path.name}: no matrix")
            start += len(marker)
            matrix = np.empty(((end - start) // 4 * 3 // 4 // dim, dim), dtype=np.float32)
            flat, written, step = matrix.reshape(-1).view(np.uint8), 0, 4 * (1 << 20)      # base64 decodes in 4-char units
            for offset in range(start, end, step):
                raw = base64.b64decode(view[offset:min(offset + step, end)])
                usable = min(len(raw), len(flat) - written)
                flat[written:written + usable] = np.frombuffer(raw, dtype=np.uint8)[:usable]
                written += usable
            if written != len(flat):
                raise ValueError(f"{path.name}: the matrix is shorter than its records")
    index = {}
    for row, record in enumerate(iter_array_after(path, '"data": [')):
        text = record.get("content") if isinstance(record, dict) else None
        if isinstance(text, str) and row < len(matrix):
            index[hashlib.sha1(text.encode("utf-8")).digest()] = row
    return index, matrix


async def vectors(target: Target, folder: Path, passages: int, entities: int, relations: int, apply: bool) -> dict:
    from lightrag.tools.rebuild_vdb import (check_vdb_consistency, rebuild_chunks_vdb, rebuild_entities_vdb,
                                            rebuild_relationships_vdb)
    failed = []
    if apply:
        jobs = (("entity", "vdb_entities.json", lambda: rebuild_entities_vdb(target.graph, target.entities, target.config)),
                ("relation", "vdb_relationships.json", lambda: rebuild_relationships_vdb(target.graph, target.relations, target.config)),
                ("passage", "vdb_chunks.json", lambda: rebuild_chunks_vdb(target.kv["text_chunks"], target.chunks)))
        for label, file_name, job in jobs:
            started = time.time()
            target.reuse.update(reused=0, embedded=0)
            target.reuse["index"], target.reuse["matrix"] = stored_vectors(folder / file_name)
            stats = await job()
            log(f"{label} vectors: {target.reuse['reused']} reused from LightRAG's files, "
                f"{target.reuse['embedded']} newly embedded")
            target.reuse["index"], target.reuse["matrix"] = {}, None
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
    result["complete"] = (counts["entity"] == entities and counts["relation"] == relations and counts["passage"] == passages
                          and not any(missing.values()) and not failed and bool(report.get("consistent")))
    log(f"vectors: {counts} (expected {result['expected']}); without a vector: {missing}")
    return result


async def run(args) -> bool:
    folder = Path(os.environ.get("WORKING_DIR", "/app/data/rag_storage"))
    if os.environ.get("WORKSPACE"):
        folder = folder / os.environ["WORKSPACE"]
    if not (folder / GRAPH_FILE).exists():
        raise SystemExit(f"no graph file in {folder}; nothing was changed")
    token = os.environ.get("KG_MIGRATE_TO_POSTGRES", "")
    if args.apply and token:
        (folder.parent / "migration-started").write_text(token)     # read by the start script: never auto-repeat a run
    before = fingerprint(folder)
    log(f"source: {folder} ({len(before)} files). Mode: {'COPY + compare' if args.apply else 'compare only'}")
    target = Target(args.fake_embedding)
    await target.open()
    results = []
    try:
        counts = {}
        for name in KV_STORES:
            results.append(await copy_and_compare(name, folder / f"kv_store_{name}.json", target.kv[name], args.apply))
            counts[name] = results[-1]["source"]
        results.append(await copy_and_compare("doc_status", folder / "kv_store_doc_status.json", target.doc_status, args.apply))
        nodes, edges = read_graph(folder / GRAPH_FILE)
        results.append(await copy_graph(nodes, edges, target.graph, args.apply))
        relations = len({tuple(sorted((u, v))) for u, v, _ in edges})
        if not args.skip_vectors:
            results.append(await vectors(target, folder, counts["text_chunks"], len(nodes), relations, args.apply))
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
