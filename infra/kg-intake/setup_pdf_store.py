#!/usr/bin/env python3
# Last updated: 2026-12-01 UTC · Claude (Opus 5.5) · one-time setup for knowledge_graph.pdf_source on the kg-lightrag branch
"""Create knowledge_graph.pdf_source on the kg-lightrag Neon branch and a login for the intake service.

    python3 infra/kg-intake/setup_pdf_store.py            # apply SQL, (re)issue the writer password, verify
    python3 infra/kg-intake/setup_pdf_store.py --verify   # only check the saved credential

Uses the owner credential from the repo's .env.dev (same owner role on the child branch) with the host swapped to
the kg-lightrag endpoint. The writer's connection string is written to infra/lightrag-cloud/.env.pdfstore
(git-ignored, chmod 600) as KG_PDF_DATABASE_URL; it is never printed. Paste that value into the Render service
meatcode-kg-intake (Environment → KG_PDF_DATABASE_URL).
"""
import argparse
import os
import secrets
import sys
from pathlib import Path
from urllib.parse import quote, urlparse

import psycopg2

ROOT = Path(__file__).resolve().parents[2]
KG_HOST = "ep-lucky-base-almg2v17.c-3.eu-central-1.aws.neon.tech"   # kg-lightrag (br-crimson-fog-alm2s63w), direct host
OUT = ROOT / "infra/lightrag-cloud/.env.pdfstore"
ROLE = "kg_intake_writer"


def owner_url() -> str:
    for line in (ROOT / ".env.dev").read_text().splitlines():
        if line.startswith("DATABASE_URL="):
            u = urlparse(line.split("=", 1)[1].strip().strip("'\""))
            if "ep-morning-sound" not in (u.hostname or ""):
                sys.exit("refusing: .env.dev does not point at the dev endpoint")
            return u._replace(netloc=f"{quote(u.username)}:{quote(u.password)}@{KG_HOST}").geturl()
    sys.exit("DATABASE_URL not found in .env.dev")


def saved_url() -> str:
    for line in OUT.read_text().splitlines():
        if line.startswith("KG_PDF_DATABASE_URL="):
            return line.split("=", 1)[1].strip()
    sys.exit(f"KG_PDF_DATABASE_URL not found in {OUT.relative_to(ROOT)}")


def verify(url: str) -> None:
    con = psycopg2.connect(url, connect_timeout=20)
    try:
        cur = con.cursor()
        cur.execute("SELECT current_user, current_database(), (SELECT count(*) FROM knowledge_graph.pdf_source)")
        user, db, n = cur.fetchone()
        cur.execute("SELECT has_table_privilege('knowledge_graph.pdf_source','UPDATE'), has_table_privilege('knowledge_graph.pdf_source','DELETE')")
        upd, dele = cur.fetchone()
        print(f"writer login OK: user={user} db={db} rows={n} can_update={upd} can_delete={dele}")
        if upd or dele:
            sys.exit("writer has more rights than intended")
    finally:
        con.close()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    args = ap.parse_args()
    if args.verify:
        return verify(saved_url())
    owner = owner_url()
    con = psycopg2.connect(owner, connect_timeout=30)
    con.autocommit = True
    try:
        cur = con.cursor()
        cur.execute("SELECT current_database()")
        db = cur.fetchone()[0]
        cur.execute((Path(__file__).with_name("neon_pdf_source.sql")).read_text())
        password = secrets.token_urlsafe(32)
        cur.execute(f"ALTER ROLE {ROLE} LOGIN PASSWORD %s", (password,))
    finally:
        con.close()
    url = f"postgresql://{ROLE}:{quote(password)}@{KG_HOST}/{db}?sslmode=require"
    OUT.write_text(f"# kg-lightrag branch writer for meatcode-kg-intake (KG_PDF_DATABASE_URL); never commit\nKG_PDF_DATABASE_URL={url}\n")
    os.chmod(OUT, 0o600)
    print(f"schema + role applied on kg-lightrag; credential saved to {OUT.relative_to(ROOT)} (not printed)")
    verify(url)


if __name__ == "__main__":
    main()
