# Last updated: 2026-12-10 16:55 UTC · Claude (Sonnet 5.5) · NEW — measures why migration 0044 has no global HNSW index on memory_facts.embedding (synthetic vectors only)
"""
Experiment, not a test (the name does not match test_*.py, so suite discovery ignores it).

Question: the 0039 draft had ONE hnsw index over every user's accepted facts. Per-user retrieval then filters by user_id
AFTER the nearest-neighbour search. Does that return fewer rows than asked for?

Method: on a SCRATCH database that already has 0031 + 0044 (same guards as tests/test_memory_rls_isolation.py), insert
USERS synthetic users x PER_USER random 1024-d vectors as 'accepted' facts, create the draft's index, then for every user run
`... ORDER BY embedding <=> q LIMIT K` as a restricted role under RLS, with and without the index, and report how many rows come back.
Everything it writes is removed at the end.

    MEMORY_RLS_TEST_DATABASE_URL=postgresql://<admin>@<host>/<db_with_test_in_name> python3 tests/memory_hnsw_post_filter_experiment.py
"""
import os
import secrets
import sys
from urllib.parse import quote, urlsplit, urlunsplit

import psycopg2
from psycopg2 import sql

URL = os.environ.get("MEMORY_RLS_TEST_DATABASE_URL", "").strip()
USERS, PER_USER, K = 20, 300, 10
ROLE = "memory_exp_app"
INDEX = "CREATE INDEX memory_facts_embedding_idx ON memory_module.memory_facts USING hnsw (embedding vector_cosine_ops) WHERE status = 'accepted'"
RANDOM_VECTOR = "(SELECT array_agg(random()::real - 0.5) FROM generate_series(1, 1024))::vector(1024)"


def main():
    if not URL:
        sys.exit("set MEMORY_RLS_TEST_DATABASE_URL to a scratch database")
    adm = psycopg2.connect(URL, connect_timeout=30)
    adm.autocommit = True
    cur = adm.cursor()
    cur.execute("SELECT current_database()")
    db = cur.fetchone()[0]
    if "test" not in db:
        sys.exit(f"refusing: database {db!r} does not contain 'test'")
    cur.execute("SELECT count(*) FROM public.app_users")
    if cur.fetchone()[0] != 0:
        sys.exit("refusing: public.app_users has rows")
    cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
    print(f"database {db}, pgvector {cur.fetchone()[0]}, {USERS} users x {PER_USER} facts, LIMIT {K}")

    password = secrets.token_urlsafe(24)
    p = urlsplit(URL)
    app_url = urlunsplit((p.scheme, f"{ROLE}:{quote(password, safe='')}@{p.hostname}", p.path, p.query, p.fragment))
    role = sql.Identifier(ROLE)
    try:
        cur.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(role, sql.Literal(password)))
        cur.execute(sql.SQL("GRANT USAGE ON SCHEMA memory_module TO {}").format(role))
        cur.execute(sql.SQL("GRANT SELECT ON memory_module.memory_facts TO {}").format(role))
        users = []
        for i in range(USERS):
            cur.execute("INSERT INTO public.app_users (email, password_hash) VALUES (%s, 'x') RETURNING id", (f"rls-test-exp{i}-{secrets.token_hex(3)}@example.invalid",))
            uid = cur.fetchone()[0]
            cur.execute("""INSERT INTO memory_module.memory_imports (user_id, source, categories, policy_version, consented_at)
                           VALUES (%s, 'paste', ARRAY['interests'], 'exp', now()) RETURNING id""", (uid,))
            imp = cur.fetchone()[0]
            cur.execute(f"""INSERT INTO memory_module.memory_facts (user_id, import_id, kind, category, text, status, accepted_at, embedding)
                            SELECT %s, %s, 'interest', 'interests', 'synthetic ' || g, 'accepted', now(), {RANDOM_VECTOR}
                            FROM generate_series(1, %s) g""", (uid, imp, PER_USER))
            users.append(uid)
        cur.execute("ANALYZE memory_module.memory_facts")

        app = psycopg2.connect(app_url, connect_timeout=30)

        def probe(label, setting_sql=None):
            counts, plans = [], set()
            for uid in users:
                c = app.cursor()
                c.execute("SELECT set_config('app.user_id', %s, true)", (str(uid),))
                if setting_sql:
                    c.execute(setting_sql)
                c.execute(f"SELECT id FROM memory_module.memory_facts WHERE status = 'accepted' ORDER BY embedding <=> {RANDOM_VECTOR} LIMIT {K}")
                counts.append(len(c.fetchall()))
                if uid == users[0]:
                    c.execute(f"EXPLAIN SELECT id FROM memory_module.memory_facts WHERE status = 'accepted' ORDER BY embedding <=> {RANDOM_VECTOR} LIMIT {K}")
                    plans.update(r[0].strip() for r in c.fetchall() if "Scan" in r[0])
                app.rollback()
            short = sum(1 for n in counts if n < K)
            print(f"{label}\n   rows returned per user (want {K}): min {min(counts)}, mean {sum(counts) / len(counts):.1f}, max {max(counts)}; "
                  f"users getting fewer than {K}: {short}/{USERS}\n   plan: {sorted(plans)}")

        probe("A. no vector index (exact search inside the user's own rows)")
        cur.execute(INDEX)
        probe("B. the 0039 draft's global HNSW index, default settings")
        probe("C. same index, hnsw.ef_search = 200", "SET LOCAL hnsw.ef_search = 200")
        probe("D. same index, hnsw.iterative_scan = relaxed_order (pgvector >= 0.8)", "SET LOCAL hnsw.iterative_scan = relaxed_order")
        # E and F are FORCED, not natural: the planner is left with no better path than the HNSW index, to show the mechanism that
        # would bite if it ever chose that index (e.g. a user with thousands of facts). Not what happens at this scale (A to D).
        cur.execute("DROP INDEX memory_module.memory_facts_user_status_idx")
        probe("E. FORCED: btree index dropped and seq scan off, so only the global HNSW index is left, default settings", "SET LOCAL enable_seqscan = off")
        probe("F. FORCED as E, with hnsw.iterative_scan = relaxed_order", "SET LOCAL enable_seqscan = off; SET LOCAL hnsw.iterative_scan = relaxed_order")
        app.close()
    finally:
        cur.execute("CREATE INDEX IF NOT EXISTS memory_facts_user_status_idx ON memory_module.memory_facts (user_id, status)")   # as in 0044
        cur.execute("DROP INDEX IF EXISTS memory_module.memory_facts_embedding_idx")
        cur.execute("DELETE FROM public.app_users WHERE email LIKE 'rls-test-exp%@example.invalid'")   # cascades to imports and facts
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ROLE,))
        if cur.fetchone():
            for stmt in ("REVOKE ALL ON ALL TABLES IN SCHEMA memory_module FROM {}", "REVOKE ALL ON SCHEMA memory_module FROM {}"):
                cur.execute(sql.SQL(stmt).format(role))
            cur.execute(sql.SQL("DROP ROLE {}").format(role))
        cur.execute("SELECT count(*) FROM memory_module.memory_facts")
        print(f"cleanup: memory_facts rows left = {cur.fetchone()[0]}")
        adm.close()


if __name__ == "__main__":
    main()
