"""Small, offline checks for the onboarding export parser and consent gate."""
import io
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from memory import http  # noqa: E402
from memory.http import _ProfileDistiller, _upload  # noqa: E402


def multipart(filename="profile.txt", content=b"I am a food scientist."):
    boundary = b"memory-test-boundary"
    fields = [(b'form-data; name="file"; filename="' + filename.encode() + b'"', b"application/octet-stream", content),
              (b'form-data; name="categories"', b"text/plain; charset=utf-8", b"persona,style"),
              (b'form-data; name="consent"', b"text/plain; charset=utf-8", b"yes")]
    chunks = []
    for disposition, content_type, value in fields:
        chunks.extend([b"--" + boundary + b"\r\nContent-Disposition: " + disposition + b"\r\nContent-Type: " + content_type + b"\r\n\r\n", value, b"\r\n"])
    chunks.append(b"--" + boundary + b"--\r\n")
    return b"".join(chunks)


class Handler:
    def __init__(self, filename="profile.txt", content=b"I am a food scientist."):
        self.body = multipart(filename, content)
        self.headers = {"Content-Length": str(len(self.body)), "Content-Type": "multipart/form-data; boundary=memory-test-boundary"}
        self.rfile = io.BytesIO(self.body)


class UploadParserTests(unittest.TestCase):
    def test_reads_utf8_text_with_explicit_categories_and_consent(self):
        name, text, categories = _upload(Handler())
        self.assertEqual(name, "profile.txt")
        self.assertEqual(text, "I am a food scientist.")
        self.assertEqual(categories, ["persona", "style"])

    def test_rejects_unapproved_or_non_text_formats(self):
        h = Handler(filename="archive.zip")
        with self.assertRaisesRegex(ValueError, r"\.txt"):
            _upload(h)


class ProfileDistillerTests(unittest.TestCase):
    def test_semantic_snippets_are_not_proposed_in_the_onboarding_mvp(self):
        class Inner:
            def distil(self, text, categories):
                return [{"kind": "persona"}, {"kind": "snippet"}]
        self.assertEqual([x["kind"] for x in _ProfileDistiller(Inner()).distil("text", ["persona"])], ["persona"])


class ImportSubmitTests(unittest.TestCase):
    class Service:
        def __init__(self, facts):
            self.facts = facts
            self.calls = {}

        def start_import(self, user_id, source, categories, policy_version, *, text, source_label):
            self.calls["start"] = (user_id, source, categories, policy_version, text, source_label)
            return {"import_id": "import-123", "removed": 1}

        def propose_facts(self, user_id, import_id):
            self.calls["propose"] = (user_id, import_id)
            return datetime.now(timezone.utc)

        def get_review(self, user_id, import_id):
            self.calls["get_review"] = (user_id, import_id)
            return {"facts": self.facts}

        def commit_facts(self, user_id, import_id, accepted_ids):
            self.calls["commit"] = (user_id, import_id, accepted_ids)
            return {"status": "committed" if accepted_ids else "discarded", "accepted": len(accepted_ids),
                    "raw_deleted": True}

    class PostHandler(Handler):
        def __init__(self):
            super().__init__()
            self._session_user = lambda: {"id": 42}
            self.responses = []
            self._send_json = lambda data, status: self.responses.append((status, data))
            self.log_error = lambda *args: None

    def test_one_submit_commits_validated_selected_category_facts_and_confirms_saved_count(self):
        facts = [
            {"id": 11, "kind": "persona", "category": "persona", "text": "I am a food scientist."},
            {"id": 12, "kind": "style", "category": "style", "text": "I prefer concise answers."},
        ]
        svc, handler = self.Service(facts), self.PostHandler()
        with mock.patch("memory.http._service", return_value=svc), mock.patch("user_accounts.same_origin", return_value=True):
            self.assertTrue(http.handle_post(handler, "/api/account/memory/import"))

        status, response = handler.responses[0]
        self.assertEqual(status, 200)
        self.assertEqual(svc.calls["start"][1:3], ("export_file", ["persona", "style"]))
        self.assertEqual(svc.calls["start"][5], "Personal AI export")
        self.assertEqual(svc.calls["commit"], (42, "import-123", [11, 12]))
        self.assertEqual(response["saved"], 2)
        self.assertTrue(response["upload_deleted"])
        self.assertEqual([f["text"] for f in response["facts"]], [f["text"] for f in facts])

    def test_no_validated_facts_are_saved_or_reported_as_ready_profile(self):
        svc, handler = self.Service([]), self.PostHandler()
        with mock.patch("memory.http._service", return_value=svc), mock.patch("user_accounts.same_origin", return_value=True):
            http.handle_post(handler, "/api/account/memory/import")

        status, response = handler.responses[0]
        self.assertEqual(status, 200)
        self.assertEqual(svc.calls["commit"], (42, "import-123", []))
        self.assertEqual(response["saved"], 0)
        self.assertTrue(response["discarded"])
        self.assertEqual(response["facts"], [])


if __name__ == "__main__":
    unittest.main()
