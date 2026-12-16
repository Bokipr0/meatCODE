"""Authenticated HTTP adapter for per-user memory onboarding and management."""
import json
import os
import threading
import time
from email import policy
from email.parser import BytesParser
from urllib.parse import parse_qs, urlparse

from . import constants as C
from .distill import LLMDistiller
from .errors import MemoryServiceError, NotConfigured
from .service import MemoryService
from .store import PgStore

POLICY_VERSION = "memory-onboarding-v2-2026-12-16"
MAX_BODY_BYTES = C.MAX_PASTE_CHARS * 5 + 65536


def start_maintenance_thread(flag_is_on, *, interval_seconds=300):
    """Run expired-upload deletion at five-minute intervals for all accounts."""
    def run():
        while True:
            if flag_is_on() and os.environ.get("MEMORY_DATABASE_URL"):
                try:
                    svc = MemoryService(PgStore(os.environ["MEMORY_DATABASE_URL"]))
                    result = svc.run_maintenance()
                    if result["errors"]:
                        print("[memory] maintenance had %d isolated errors" % len(result["errors"]))
                except Exception as exc:
                    print("[memory] maintenance unavailable: %s" % type(exc).__name__)
            time.sleep(interval_seconds)
    thread = threading.Thread(target=run, name="memory-maintenance", daemon=True)
    thread.start()
    return thread


class _ProfileDistiller:
    """MVP profile import: facts only; semantic snippet embeddings are a later stage."""
    def __init__(self, inner):
        self.inner = inner

    def distil(self, text, categories):
        return [fact for fact in self.inner.distil(text, categories) if fact.get("kind") != "snippet"]


def _service(handler):
    dsn = os.environ.get("MEMORY_DATABASE_URL")
    if not dsn:
        raise NotConfigured("memory database is not configured")

    def call_model(system, user, *, max_output_tokens):
        response = handler._llm_client().messages.create(
            model=os.environ.get("MEMORY_DISTILL_MODEL", "claude-haiku-4-5-20251001"),
            max_tokens=max_output_tokens,
            system=system,
            messages=[{"role": "user", "content": user}],
            timeout=45,
        )
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text")
        if not text:
            raise ValueError("empty extraction response")
        return text

    distiller = _ProfileDistiller(LLMDistiller(call_model, max_input_chars=C.MAX_PASTE_CHARS, max_output_tokens=1200,
                                                max_total_tokens=8000, max_facts=C.MAX_FACTS_PER_IMPORT))
    return MemoryService(PgStore(dsn), distiller=distiller,
                         policy_versions=(POLICY_VERSION,), delete_raw_on_commit=True)


def _json(handler, status, data):
    handler._send_json(data, status)


def _user_id(handler):
    user = handler._session_user()
    return user["id"] if user else None


def _upload(handler):
    try:
        size = int(handler.headers.get("Content-Length", "0"))
    except ValueError:
        raise ValueError("Invalid upload size.") from None
    if size <= 0 or size > MAX_BODY_BYTES:
        raise ValueError("Choose a file under 12,000 characters.")
    content_type = handler.headers.get("Content-Type", "")
    if not content_type.lower().startswith("multipart/form-data"):
        raise ValueError("Choose a text, Markdown, or JSON export file.")
    raw = handler.rfile.read(size)
    message = BytesParser(policy=policy.default).parsebytes(
        b"Content-Type: " + content_type.encode("ascii", "replace") + b"\r\nMIME-Version: 1.0\r\n\r\n" + raw
    )
    fields, upload = {}, None
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        payload = part.get_payload(decode=True) or b""
        if name == "file":
            upload = (part.get_filename() or "memory.txt", payload)
        elif name:
            fields[name] = payload.decode("utf-8", "replace")
    if upload is None:
        raise ValueError("Choose a memory export file.")
    filename, content = upload
    ext = os.path.splitext(filename.lower())[1]
    if ext not in (".txt", ".md", ".json"):
        raise ValueError("Use a .txt, .md, or .json export.")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise ValueError("The file must be UTF-8 text.") from None
    if ext == ".json":
        try:
            obj = json.loads(text)
        except ValueError:
            raise ValueError("The JSON export could not be read.") from None
        pieces = []

        def collect(value, key=""):
            if len(pieces) >= 200:
                return
            if isinstance(value, dict):
                for k, v in value.items():
                    if str(k).lower() not in {"id", "uuid", "email", "timestamp", "created_at", "updated_at", "author", "role"}:
                        collect(v, str(k))
            elif isinstance(value, list):
                for child in value:
                    collect(child, key)
            elif isinstance(value, str) and value.strip():
                pieces.append((key + ": " if key else "") + value.strip())
        collect(obj)
        text = "\n".join(pieces)
    if not text.strip() or len(text) > C.MAX_PASTE_CHARS:
        raise ValueError("The export must contain 1–12,000 characters of text.")
    cats = [c for c in (fields.get("categories", "").split(",")) if c]
    if fields.get("consent") != "yes":
        raise ValueError("Confirm the memory import details before submitting.")
    return filename[:C.MAX_LABEL_CHARS], text, cats


def handle_get(handler, path):
    if not path.startswith("/api/account/memory"):
        return False
    uid = _user_id(handler)
    if not uid:
        _json(handler, 401, {"error": "Sign in to continue."})
        return True
    try:
        svc = _service(handler)
        if path == "/api/account/memory":
            _json(handler, 200, {"profile": svc.get_profile(uid), "imports": svc.list_imports(uid),
                                 "facts": svc.list_facts(uid)})
        elif path == "/api/account/memory/review":
            iid = parse_qs(urlparse(handler.path).query).get("id", [""])[0]
            _json(handler, 200, svc.get_review(uid, iid))
        else:
            _json(handler, 404, {"error": "Not found."})
    except NotConfigured:
        _json(handler, 503, {"error": "Memory import is not ready on this site yet. Please try again later."})
    except MemoryServiceError as exc:
        _json(handler, 400, {"error": str(exc)})
    except Exception as exc:
        handler.log_error("memory read failed: %s", type(exc).__name__)
        _json(handler, 503, {"error": "Memory profile is temporarily unavailable."})
    return True


def handle_post(handler, path):
    if not path.startswith("/api/account/memory/"):
        return False
    uid = _user_id(handler)
    if not uid:
        _json(handler, 401, {"error": "Sign in to continue."})
        return True
    if not __import__("user_accounts").same_origin(handler.headers):
        _json(handler, 403, {"error": "Cross-origin request refused."})
        return True
    try:
        if not (handler.headers.get("Content-Type") or "").lower().startswith(("application/json", "multipart/form-data")):
            raise ValueError("Use the memory import form to send this request.")
        try:
            body_size = int(handler.headers.get("Content-Length", "0"))
        except ValueError:
            body_size = MAX_BODY_BYTES + 1
        if body_size < 0 or body_size > MAX_BODY_BYTES:
            raise ValueError("The request is too large.")
        svc = _service(handler)
        if path == "/api/account/memory/import":
            _filename, text, cats = _upload(handler)
            # Do not persist the user's original filename: filenames can themselves contain personal details.
            created = svc.start_import(uid, "export_file", cats, POLICY_VERSION, text=text, source_label="Personal AI export")
            try:
                svc.propose_facts(uid, created["import_id"])
            except Exception:
                svc.delete_import(uid, created["import_id"])
                raise
            review = svc.get_review(uid, created["import_id"])
            # The user explicitly consents to the selected categories before submitting. The distiller
            # validates every proposed fact against those categories and a verbatim source excerpt. Commit
            # those validated facts in the same submit action, then erase the minimized raw upload.
            result = svc.commit_facts(uid, created["import_id"], [f["id"] for f in review["facts"]])
            saved_facts = [{"kind": f["kind"], "category": f["category"], "text": f["text"]}
                           for f in review["facts"]] if result["accepted"] else []
            _json(handler, 200, {"import_id": created["import_id"], "status": result["status"],
                                 "saved": result["accepted"], "upload_deleted": result["raw_deleted"],
                                 "removed": created["removed"], "facts": saved_facts,
                                 "discarded": result["status"] == "discarded"})
        elif path in ("/api/account/memory/commit", "/api/account/memory/delete"):
            body = handler._read_json_body()
            if not isinstance(body, dict):
                raise ValueError("Invalid request.")
            if path.endswith("/commit"):
                result = svc.commit_facts(uid, body.get("import_id"), body.get("accepted_ids", []), body.get("edits", {}))
                _json(handler, 200, result)
            else:
                svc.delete_all(uid)
                _json(handler, 200, {"ok": True})
        elif path == "/api/account/memory/pause":
            body = handler._read_json_body()
            result = svc.pause(uid) if bool((body or {}).get("paused", True)) else svc.resume(uid)
            _json(handler, 200, result)
        else:
            _json(handler, 404, {"error": "Not found."})
    except NotConfigured:
        _json(handler, 503, {"error": "Memory import is not ready on this site yet. Please try again later."})
    except (ValueError, MemoryServiceError) as exc:
        _json(handler, 400, {"error": str(exc)})
    except Exception as exc:
        handler.log_error("memory write failed: %s", type(exc).__name__)
        _json(handler, 503, {"error": "Memory import could not be completed. Your content was not added to your profile."})
    return True
