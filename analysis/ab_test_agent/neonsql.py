# Last updated: 2026-12-19 16:30 UTC · Claude (Sonnet 5.5) · NEW: scripted test agent for the blind A/B round and the sign-up / banner check (secrets come from private files named by env vars; nothing is printed)
"""Run read/write SQL on Neon over HTTPS (port 443) when 5432 is blocked. DSN is read from a file, never printed.
usage: neonsql.py <dsn-file> "<sql>"   (one statement)   or  --file path.sql  (statements split on ';\n' ... simple)"""
import json, sys, urllib.request, urllib.parse
def run(dsn_file, sql, params=None):
    dsn = open(dsn_file).read().strip()
    host = urllib.parse.urlparse(dsn).hostname
    req = urllib.request.Request("https://%s/sql" % host, method="POST",
        data=json.dumps({"query": sql, "params": params or []}).encode(),
        headers={"Neon-Connection-String": dsn, "Content-Type": "application/json", "Neon-Raw-Text-Output": "false"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        return {"error": e.read().decode()[:500], "status": e.code}
if __name__ == "__main__":
    out = run(sys.argv[1], sys.argv[2])
    if "error" in out: print("ERROR", out); sys.exit(1)
    for row in out.get("rows", []): print(" | ".join(str(row[f["name"]]) for f in out["fields"]))
    if not out.get("rows"): print("(%s, rowCount=%s)" % (out.get("command"), out.get("rowCount")))
