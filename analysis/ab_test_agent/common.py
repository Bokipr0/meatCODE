# Last updated: 2026-12-19 16:30 UTC · Claude (Sonnet 5.5) · NEW: scripted test agent for the blind A/B round and the sign-up / banner check (secrets come from private files named by env vars; nothing is printed)
import json, os, base64, sys
GATE = json.load(open(os.environ.get("AB_GATE_FILE", os.path.expanduser("~/.ab_test_agent/site_gate.json"))))
def install_overrides(ctx, files=None, patches=None):
    """files: {url_path: local_file} served instead of the site's copy. patches: {url_path: [(old, new), ...]} applied to the site's own response."""
    def file_handler(local):
        def h(route, request=None):
            ctype = "application/javascript" if local.endswith(".js") else "text/css" if local.endswith(".css") else "text/html"
            route.fulfill(status=200, body=open(local, "rb").read(), headers={"Content-Type": ctype + "; charset=utf-8", "Cache-Control": "no-store"})
        return h
    def patch_handler(pairs):
        def h(route, request=None):
            try:
                auth = "Basic " + base64.b64encode(("%s:%s" % (GATE["SITE_USER"], GATE["SITE_PASSWORD"])).encode()).decode()
                resp = route.fetch(headers=dict(route.request.headers, authorization=auth)); body = resp.text()
                for old, new in pairs:
                    if old not in body: raise AssertionError("patch target not found: " + old[:60])
                    body = body.replace(old, new)
                route.fulfill(response=resp, body=body)
            except Exception as e:
                print("WARN  override failed (%s); serving the site's own copy" % str(e)[:100], file=sys.stderr, flush=True)
                route.continue_()
        return h
    for url_path, local in (files or {}).items():
        ctx.route("**" + url_path + "*", file_handler(local))
    for url_path, pairs in (patches or {}).items():
        ctx.route("**" + url_path, patch_handler(pairs))
def overrides_from_env(wt=os.environ.get("AB_REPO", os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))):
    if os.environ.get("AB_LOCAL") != "1": return {}, {}
    files = {"/app/assets/user-profile.js": wt + "/app/assets/user-profile.js"}
    patches = {"/app/meatcode_mockup.html": [("body:not(.ff-sidebar_profile_card) .user-card:not(.mc-acct) { display: none; }",
                                              "body:not(.ff-sidebar_profile_card) .user-card:not(.mc-acct):not(.mc-me) { display: none; }")]}
    return files, patches
