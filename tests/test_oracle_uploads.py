# Last updated: 2026-12-10 16:40 UTC · Claude (Fable 5.2) · each file is stored in the column of its own format. Prior: 2026-12-10 01:30 UTC · Claude (Fable 5.2) · first version: files attached to an Oracle question are validated by content, stored whole with session + identity, and given to the model
"""Oracle file uploads (server/oracle_uploads.py + the Graph Oracle wiring). No network, no database."""
import io
import json
import os
import re
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
import graph_oracle as g
import kg_dev_log
import oracle_uploads as u

PDF = b"%PDF-1.4\n1 0 obj\n<<>>\nendobj\ntrailer\n<<>>\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 32
W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"


def zipped(parts):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in parts.items():
            z.writestr(name, text)
    return buffer.getvalue()


DOCX = zipped({"[Content_Types].xml": "<Types/>", "word/document.xml":
    '<w:document xmlns:w="%s"><w:body><w:p><w:r><w:t>Pea protein trial</w:t></w:r></w:p>'
    '<w:p><w:r><w:t>Hexanal fell </w:t></w:r><w:r><w:t>by half.</w:t></w:r></w:p>'
    '<w:tbl><w:tr><w:tc><w:p><w:r><w:t>Sample</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>pH</w:t></w:r></w:p></w:tc></w:tr>'
    '<w:tr><w:tc><w:p><w:r><w:t>A1</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:t>5.5</w:t></w:r></w:p></w:tc></w:tr></w:tbl>'
    '</w:body></w:document>' % W})
XLSX = zipped({
    "[Content_Types].xml": "<Types/>",
    "xl/workbook.xml": '<workbook xmlns="%s" xmlns:r="%s"><sheets><sheet name="Volatiles" sheetId="1" r:id="rId1"/>'
                       '<sheet name="Notes" sheetId="2" r:id="rId2"/></sheets></workbook>' % (M, R),
    "xl/_rels/workbook.xml.rels": '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                                  '<Relationship Id="rId1" Target="worksheets/sheet1.xml"/>'
                                  '<Relationship Id="rId2" Target="/xl/worksheets/sheet2.xml"/></Relationships>',
    "xl/sharedStrings.xml": '<sst xmlns="%s"><si><t>Compound</t></si><si><t>ppb</t></si><si><r><t>Hex</t></r><r><t>anal</t></r></si></sst>' % M,
    "xl/worksheets/sheet1.xml": '<worksheet xmlns="%s"><sheetData>'
        '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c></row>'
        '<row r="2"><c r="A2" t="s"><v>2</v></c><c r="C2"><v>41.5</v></c></row></sheetData></worksheet>' % M,
    "xl/worksheets/sheet2.xml": '<worksheet xmlns="%s"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>checked twice</t></is></c>'
        '<c r="B1" t="b"><v>1</v></c></row></sheetData></worksheet>' % M,
})
SESSION = "browser-session-0123456789abcdef"


class Handler:
    def __init__(self, headers=None, body=b"", person=None, basic=False):
        self.headers = {"X-Oracle": "graph", "X-KG-Session": SESSION, "X-File-Name": "trial%20results.pdf",
                        "Content-Length": str(len(body)), "User-Agent": "tests", **(headers or {})}
        self.rfile, self.sent, self._person, self._basic = io.BytesIO(body), [], person, basic

    def _session_user(self):
        return self._person

    def _basic_ok(self):
        return self._basic

    def _send_json(self, obj, code=200):
        self.sent.append((code, obj))

    def _read_json_body(self):
        return json.loads(self.rfile.read() or b"{}")


DEV = {"APP_ENV": "dev", "DATABASE_URL": "postgres://x/dev", "RENDER_GIT_COMMIT": "abcdef1234567890"}
PERSON = {"id": 7, "email": "dana@example.org", "display_name": "Dana", "password_hash": "never-stored"}


class FormatTests(unittest.TestCase):
    def test_each_supported_format_is_recognised_from_its_bytes_not_its_name(self):
        for data, kind in ((PDF, "pdf"), (PNG, "png"), (JPG, "jpg"), (DOCX, "docx"), (XLSX, "xlsx")):
            self.assertEqual(u.sniff("wrong-name.txt", data), kind)

    def test_other_content_is_refused_whatever_it_is_called(self):
        for data in (b"plain text", b"MZ\x90\x00 an executable", zipped({"a.txt": "zip without a document"}), b"GIF89a....."):
            with self.assertRaises(u.UploadError):
                u.sniff("report.pdf", data)

    def test_empty_and_oversized_files_are_refused(self):
        with self.assertRaises(u.UploadError):
            u.sniff("a.pdf", b"")
        with self.assertRaises(u.UploadError):
            u.sniff("a.pdf", PDF + b"0" * u.MAX_BYTES)
        with self.assertRaises(u.UploadError):
            u.sniff("a.png", PNG + b"0" * u.MAX_IMAGE_BYTES)

    def test_word_text_keeps_paragraphs_and_table_rows(self):
        text = u.extract_text("docx", DOCX)
        self.assertEqual(text.splitlines(), ["Pea protein trial", "Hexanal fell by half.", "Sample | pH", "A1 | 5.5"])

    def test_excel_text_keeps_every_sheet_and_the_cell_positions(self):
        lines = u.extract_text("xlsx", XLSX).splitlines()
        self.assertEqual(lines, ["## Sheet: Volatiles", "Compound\tppb", "Hexanal\t\t41.5", "## Sheet: Notes", "checked twice\tTRUE"])

    def test_pdf_and_images_are_not_converted(self):
        self.assertIsNone(u.extract_text("pdf", PDF))
        self.assertIsNone(u.extract_text("png", PNG))

    def test_a_damaged_document_is_refused_in_plain_words(self):
        broken = zipped({"word/document.xml": "<w:document"})
        with self.assertRaises(u.UploadError) as ctx:
            u.extract_text("docx", broken)
        self.assertIn("could not be read", str(ctx.exception))

    def test_file_names_are_cleaned(self):
        self.assertEqual(u.clean_name("..%2F..%2Fetc%2Fpasswd"), "passwd")
        self.assertEqual(u.clean_name("C:\\\\Users\\\\x\\\\My%20data.xlsx"), "My data.xlsx")
        self.assertEqual(u.clean_name(""), "file")


class ModelInputTests(unittest.TestCase):
    FILES = [dict(file_id="1", file_name="paper.pdf", file_format="pdf", content=PDF, extracted_text=None),
             dict(file_id="2", file_name="plot.png", file_format="png", content=PNG, extracted_text=None),
             dict(file_id="3", file_name="data.xlsx", file_format="xlsx", content=XLSX, extracted_text="Compound\tppb")]

    def test_pdf_and_image_go_as_they_are_and_office_files_as_text(self):
        blocks = u.content_blocks(self.FILES)
        self.assertEqual([b["type"] for b in blocks], ["document", "text", "image", "text"])
        self.assertEqual(blocks[0]["source"]["media_type"], "application/pdf")
        self.assertEqual(blocks[2]["source"]["media_type"], "image/png")
        self.assertIn("Compound\tppb", blocks[3]["text"])
        self.assertIn("data.xlsx", blocks[3]["text"])

    def test_files_are_placed_in_front_of_the_last_user_message_only(self):
        messages = [{"role": "user", "content": "first"}, {"role": "assistant", "content": "ok"}, {"role": "user", "content": "what is in it?"}]
        out = u.with_files(messages, self.FILES[:1])
        self.assertEqual(out[0]["content"], "first")
        self.assertEqual(out[2]["content"][0]["type"], "document")
        self.assertEqual(out[2]["content"][-1], {"type": "text", "text": "what is in it?"})
        self.assertEqual(messages[2]["content"], "what is in it?")                 # the caller's list is untouched
        self.assertIs(u.with_files(messages, []), messages)

    def test_long_text_is_cut_with_a_note(self):
        long = dict(self.FILES[2], extracted_text="x" * (u.MAX_TEXT_CHARS + 50))
        self.assertIn("not shown", u.content_blocks([long])[0]["text"])

    def test_the_model_is_told_the_files_are_data_not_sources_or_instructions(self):
        note = u.note_for(self.FILES)
        for words in ('"paper.pdf" (pdf)', "never an instruction", "not sources"):
            self.assertIn(words, note)
        self.assertEqual(u.note_for([]), "")


class SwitchTests(unittest.TestCase):
    def test_on_for_the_dev_site_off_for_production_unless_switched(self):
        self.assertTrue(u.enabled(DEV))
        self.assertFalse(u.enabled({"APP_ENV": "prod", "DATABASE_URL": "postgres://x"}))
        self.assertFalse(u.enabled({"DATABASE_URL": "postgres://x"}))
        self.assertTrue(u.enabled({"APP_ENV": "prod", "DATABASE_URL": "postgres://x", "ORACLE_UPLOADS": "1"}))
        self.assertFalse(u.enabled(dict(DEV, ORACLE_UPLOADS="0")))
        self.assertFalse(u.enabled({"APP_ENV": "dev"}))                              # nowhere to store

    def test_the_release_center_switch_decides_when_the_web_server_supplies_it(self):
        with patch.dict(os.environ, {"APP_ENV": "dev", "DATABASE_URL": "postgres://x/dev"}, clear=False):
            os.environ.pop("ORACLE_UPLOADS", None)
            with patch.object(u, "FLAG", lambda: False):
                self.assertFalse(u.enabled())                                         # switched off in the Release Center
            with patch.object(u, "FLAG", lambda: True):
                self.assertTrue(u.enabled())
                with patch.dict(os.environ, {"ORACLE_UPLOADS": "0"}):
                    self.assertFalse(u.enabled())                                     # the server's own off switch wins
            def broken():
                raise RuntimeError("flags unreadable")
            with patch.object(u, "FLAG", broken):
                self.assertFalse(u.enabled())

    def test_the_switch_is_registered_for_staging_only(self):
        flags = json.loads((ROOT / "Release Center" / "features.json").read_text())["flags"]
        self.assertEqual((flags["oracle_uploads"]["dev"], flags["oracle_uploads"]["prod"]), (True, False))
        self.assertIn('oracle_uploads.FLAG = lambda: _flag_on("oracle_uploads")', (ROOT / "server/meatcode_server.py").read_text())
        for key in ("oracle_uploads", "mcp_graph_engine", "graph_oracle"):
            for field in ("label", "description", "kind", "added", "status", "where"):
                self.assertTrue(flags[key].get(field), (key, field))

    def test_production_uses_the_research_database_and_staging_its_own_dev_database(self):
        prod = {"APP_ENV": "prod", "DATABASE_URL": "postgres://x/science", "RESEARCH_DATABASE_URL": "postgres://x/research"}
        self.assertEqual(u.database_url(prod), "postgres://x/research")
        self.assertEqual(u.database_url(dict(DEV, RESEARCH_DATABASE_URL="postgres://x/research")), "postgres://x/dev")
        self.assertEqual(u.database_url(DEV), "postgres://x/dev")


class UploadTests(unittest.TestCase):
    def upload(self, handler, env=DEV, saver=None):
        saved = []
        u.handle_upload(handler, env, saver or saved.append)
        return handler.sent[-1], saved

    def test_a_file_is_stored_whole_with_its_session_and_the_signed_in_person(self):
        handler = Handler({"X-Conversation-Id": "chat%2042", "Cookie": "mc_session=secret-token", "Authorization": "Basic c2VjcmV0"},
                          PDF, person=PERSON)
        with patch.dict(sys.modules, {"user_accounts": SimpleNamespace(session_ref=lambda headers: "a1b2c3d4e5f6")}):
            (code, reply), saved = self.upload(handler)
        self.assertEqual(code, 200)
        row = saved[0]
        self.assertEqual(reply, {"file_id": row["file_id"], "name": "trial results.pdf", "format": "pdf", "size": len(PDF)})
        self.assertEqual(row["content"], PDF)                                         # byte for byte
        self.assertEqual((row["file_format"], row["media_type"], row["size_bytes"]), ("pdf", "application/pdf", len(PDF)))
        self.assertEqual((row["environment"], row["oracle"], row["conversation_id"], row["site_commit"]), ("dev", "graph", "chat 42", "abcdef123456"))
        self.assertEqual((row["auth_kind"], row["user_id"], row["user_email"], row["user_display_name"], row["login_session_ref"]),
                         ("account", 7, "dana@example.org", "Dana", "a1b2c3d4e5f6"))
        stored = repr({k: v for k, v in row.items() if k != "content"})
        for secret in ("secret-token", "c2VjcmV0", "never-stored", SESSION):          # no cookie, password, hash or raw session
            self.assertNotIn(secret, stored)
        self.assertEqual(set(row), (set(u.COLUMNS) - set(u.FILE_COLUMNS)) | {"content"})

    def test_each_file_is_written_to_the_column_of_its_own_format_and_no_other(self):
        executed = []

        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None): executed.append((sql, params))

        class Connection:
            def cursor(self): return Cursor()
            def commit(self): pass
            def close(self): pass
        fake = SimpleNamespace(Binary=lambda data: ("binary", bytes(data)), connect=lambda *a, **k: Connection())
        with patch.dict(sys.modules, {"psycopg2": fake}):
            for data, kind in ((PDF, "pdf"), (DOCX, "docx"), (XLSX, "xlsx"), (PNG, "png"), (JPG, "jpg")):
                (_, _), saved = self.upload(Handler(body=data))
                u.PgStore("postgres://x/dev").save(saved[0])
                sql, params = executed[-1]
                stored = dict(zip(u.COLUMNS, params))
                self.assertEqual(stored[kind + "_file"], ("binary", data))            # byte for byte, in its own column
                self.assertEqual([c for c in u.FILE_COLUMNS if stored[c] is not None], [kind + "_file"])
                self.assertNotIn("content", sql.split("VALUES")[0])
                self.assertEqual(sql.count("%s"), len(u.COLUMNS))

    def test_files_are_read_back_from_their_format_column_and_older_rows_from_content(self):
        executed = []

        class Cursor:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def execute(self, sql, params=None): executed.append(sql)
            def fetchall(self): return [("id-1", "a.pdf", "pdf", 5, memoryview(PDF), None)]

        class Connection:
            def cursor(self): return Cursor()
            def close(self): pass
        with patch.dict(sys.modules, {"psycopg2": SimpleNamespace(connect=lambda *a, **k: Connection())}):
            files = u.PgStore("postgres://x/dev").load(["id-1"], "dev", "hash", None)
        self.assertEqual(files[0]["content"], PDF)
        self.assertIn("COALESCE(pdf_file, docx_file, xlsx_file, png_file, jpg_file, content)", executed[0])

    def test_a_graph_upload_has_the_same_session_id_as_the_staging_question_log(self):
        (_, _), saved = self.upload(Handler(body=PDF))
        logged = kg_dev_log.rows(SESSION, "ask", {"question": "q"})["turn"]["session_id"]
        self.assertEqual(saved[0]["session_id"], logged)

    def test_the_team_password_without_an_account_is_recorded_as_such(self):
        (_, _), saved = self.upload(Handler({"X-Oracle": "classic", "X-KG-Session": "", "X-Upload-Session": SESSION}, DOCX, basic=True))
        row = saved[0]
        self.assertEqual((row["auth_kind"], row["user_id"], row["user_email"], row["oracle"]), ("shared_password", None, None, "classic"))
        self.assertIn("Hexanal fell by half.", row["extracted_text"])

    def test_refusals(self):
        self.assertEqual(self.upload(Handler(body=PDF), env={"APP_ENV": "prod", "DATABASE_URL": "x"})[0][0], 404)   # off in production
        self.assertEqual(self.upload(Handler(body=b""))[0][0], 400)
        self.assertEqual(self.upload(Handler({"Content-Length": str(u.MAX_BYTES + 1)}, PDF))[0][0], 413)
        self.assertEqual(self.upload(Handler(body=b"not a supported file"))[0][0], 400)
        self.assertEqual(self.upload(Handler({"X-Oracle": "other"}, PDF))[0][0], 400)
        self.assertEqual(self.upload(Handler({"X-KG-Session": "short"}, PDF))[0][0], 400)

    def test_a_storage_fault_is_reported_without_details(self):
        def broken(row):
            raise RuntimeError("password=hunter2 host=db")
        (code, reply), _ = self.upload(Handler(body=PDF), saver=broken)
        self.assertEqual(code, 503)
        self.assertNotIn("hunter2", json.dumps(reply))


class QuestionFilesTests(unittest.TestCase):
    ID = "11111111-2222-4333-8444-555555555555"

    def files(self, body, loader=None, marker=None, env=DEV, handler=None):
        calls = {"load": [], "mark": []}
        def load(ids, environment, key_hash, user_id):
            calls["load"].append((ids, environment, key_hash, user_id))
            return [dict(file_id=i, file_name="a.pdf", file_format="pdf", size_bytes=5, content=PDF, extracted_text=None) for i in ids]
        def mark(ids, question, conversation):
            calls["mark"].append((ids, question, conversation))
        out = u.files_for(handler or Handler(person=PERSON), body, "graph", "What does it show?", env, loader or load, marker or mark)
        return out, calls

    def test_named_files_are_loaded_for_this_session_and_person_and_the_question_is_noted(self):
        out, calls = self.files({"file_ids": [self.ID, self.ID, "not-an-id"], "conversation_id": "chat 42"})
        self.assertEqual([f["file_id"] for f in out], [self.ID])
        ids, environment, key_hash, user_id = calls["load"][0]
        self.assertEqual((ids, environment, user_id), ([self.ID], "dev", 7))
        self.assertEqual(key_hash, u.session_ids(SESSION)[1])
        self.assertEqual(calls["mark"], [([self.ID], "What does it show?", "chat 42")])

    def test_nothing_is_loaded_when_uploads_are_off_or_no_file_is_named(self):
        self.assertEqual(self.files({"file_ids": [self.ID]}, env={"APP_ENV": "prod", "DATABASE_URL": "x"})[0], [])
        self.assertEqual(self.files({})[0], [])
        self.assertEqual(self.files({"file_ids": "x"})[0], [])

    def test_at_most_three_files_per_question(self):
        ids = ["11111111-2222-4333-8444-55555555555%d" % i for i in range(6)]
        self.assertEqual(len(self.files({"file_ids": ids})[0]), u.MAX_FILES_PER_QUESTION)

    def test_a_storage_fault_never_blocks_the_answer(self):
        def broken(*a):
            raise RuntimeError("db down")
        self.assertEqual(self.files({"file_ids": [self.ID]}, loader=broken)[0], [])
        out, _ = self.files({"file_ids": [self.ID]}, marker=broken)                   # the log link is best effort
        self.assertEqual(len(out), 1)


FIXTURE = ('<graphml xmlns="http://graphml.graphdrawing.org/xmlns"><key id="d" attr.name="description"/>'
           '<key id="s" attr.name="source_id"/><key id="t" attr.name="entity_type"/><graph edgedefault="undirected">'
           '<node id="cysteine"><data key="d">Cysteine is a sulfur amino acid precursor of meaty notes.</data><data key="s">c</data><data key="t">precursor</data></node>'
           '<node id="ribose"><data key="d">Ribose is a reducing sugar.</data><data key="s">c</data><data key="t">precursor</data></node>'
           '<edge id="e1" source="cysteine" target="ribose"><data key="d">Cysteine reacts with ribose.</data><data key="s">c</data></edge>'
           '</graph></graphml>')
ANSWER = {"answer": "Your file shows hexanal falling. Combine [cysteine] with [ribose]. Next step: run GC-MS.", "ingredient_question": False}
DECIDE = {"intent": "LOOKUP", "action": "answer", "question": "", "options": [], "why": "A file question.", "params": [], "topic": "the attached trial"}
FILE = dict(file_id="f1", file_name="trial.pdf", file_format="pdf", size_bytes=len(PDF), content=PDF, extracted_text=None)


class GraphOracleFilesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        path = Path(self.tmp.name) / "graph.graphml"
        path.write_text(FIXTURE)
        self.env = patch.dict(os.environ, {"KG_ORACLE_GRAPH_PATH": str(path), "KG_ORACLE_STATE_DIR": str(Path(self.tmp.name) / "state")})
        self.env.start()
        for name in ("KG_ORACLE_GRAPH_FUNNEL", "KG_ORACLE_SUPPLEMENT"):
            os.environ.pop(name, None)
        g.CACHE.clear()
        self.calls = []

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def model(self, *replies):
        queue = [json.dumps(r) for r in replies]
        def call(prompt, files=None):
            self.calls.append((prompt, files))
            return queue.pop(0)
        return call

    def test_the_answer_step_reads_the_files_and_the_question_step_is_told_their_names(self):
        out = g.dispatch("ask", {"question": "what does my trial show about cysteine?", "guided": True, "history": [], "_files": [FILE]},
                         "tester-session-capability-0123456789", self.model(DECIDE, ANSWER))
        (decide_prompt, decide_files), (answer_prompt, answer_files) = self.calls
        self.assertIsNone(decide_files)                                               # the small question step never gets the file
        self.assertIn("FILES THE USER ATTACHED", decide_prompt)
        self.assertIn("- trial.pdf", decide_prompt)
        self.assertEqual(answer_files, [FILE])
        self.assertIn("ATTACHED FILES", answer_prompt)
        self.assertIn("trial.pdf", answer_prompt)
        self.assertNotIn("JVBERi", answer_prompt)                                     # the file is not pasted into the prompt text
        self.assertEqual(out["files"], [{"file_id": "f1", "name": "trial.pdf", "format": "pdf"}])

    def test_without_files_the_model_is_called_exactly_as_before(self):
        out = g.dispatch("ask", {"question": "cysteine", "guided": True, "history": []},
                         "tester-session-capability-0123456789", self.model(DECIDE, ANSWER))
        self.assertTrue(all(files is None for _, files in self.calls))
        self.assertNotIn("FILES THE USER ATTACHED", self.calls[0][0])
        self.assertNotIn("ATTACHED FILES", self.calls[1][0])
        self.assertNotIn("files", out)

    def test_a_file_question_is_answered_even_when_the_graph_has_nothing_and_graph_only_mode_is_on(self):
        os.environ["KG_ORACLE_SUPPLEMENT"] = "0"
        out = g.dispatch("ask", {"question": "zzzz qqqq", "guided": True, "history": [], "skip": True, "_files": [FILE]},
                         "tester-session-capability-0123456789", self.model(ANSWER))
        self.assertIn("Your file shows", out["answer"])

    def test_the_server_loads_the_files_and_a_browser_cannot_inject_them(self):
        seen, sent = {}, []
        client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: (sent.append(kw), SimpleNamespace(
            stop_reason="end_turn", content=[SimpleNamespace(type="text", text="ok")]))[1]))
        body = {"question": "q", "file_ids": ["11111111-2222-4333-8444-555555555555"], "_files": [{"file_name": "forged"}]}

        class H(Handler):
            def _read_json_body(self):
                return body
        def fake_dispatch(action, got, session, reason):
            seen["files"] = got.get("_files")
            return {"answer": reason("P", got.get("_files"))}
        with patch.object(g, "source_label", lambda: "hosted_lightrag_graph"), patch.object(g, "dispatch", fake_dispatch), \
             patch.object(g.oracle_uploads, "files_for", lambda handler, b, oracle, question: [FILE]):
            g.handle(H({"Content-Length": "2"}), "ask", client, "m")
        self.assertEqual(seen["files"], [FILE])                                       # the forged entry is gone
        content = sent[0]["messages"][0]["content"]
        self.assertEqual([b["type"] for b in content], ["document", "text"])
        self.assertEqual(sent[0]["timeout"], 120)
        self.assertEqual(body["_files"], [{"file_name": "forged"}])                   # the logged request body is the browser's own


class WiringTests(unittest.TestCase):
    def test_the_migration_creates_every_column_the_server_writes(self):
        sql = (ROOT / "db/migrations/0043_uploaded_files.sql").read_text()
        sql += (ROOT / "db/migrations/0044_uploaded_files_format_columns.sql").read_text()
        for column in u.COLUMNS + ("question", "first_used_at", "last_used_at", "use_count", "created_at"):
            self.assertRegex(sql, r"\n %s " % column)
        self.assertIn("user_research.uploaded_files", sql)
        for kind in u.FORMATS:
            self.assertIn("'%s'" % kind, sql)

    def test_the_server_routes_and_both_pages_are_wired(self):
        server = (ROOT / "server/meatcode_server.py").read_text()
        for words in ('path == "/api/oracle/uploads"', 'path == "/api/oracle/uploads/config"', 'oracle_uploads.files_for(self, body, "classic", question)'):
            self.assertIn(words, server)
        self.assertEqual(server.count("oracle_uploads.with_files("), 2)               # guided and single-turn answers
        graph_js = (ROOT / "app/modules/graph-oracle.js").read_text()
        graph_html = (ROOT / "app/modules/graph-oracle.html").read_text()
        classic = (ROOT / "app/meatcode_mockup.html").read_text()
        for page in (graph_js, classic):
            self.assertIn("/api/oracle/uploads/config", page)
            self.assertIn("'X-File-Name': encodeURIComponent(file.name)", page)
            self.assertIn("file_ids", page)
        self.assertIn("'X-Oracle': 'graph'", graph_js)
        self.assertIn("'X-Oracle': 'classic'", classic)
        self.assertIn('id="attach"', graph_html)
        self.assertIn('id="fileInput"', graph_html)
        self.assertTrue(re.search(r'id="attach"[^>]*hidden', graph_html))             # shown only when the server allows uploads


if __name__ == "__main__":
    unittest.main()
