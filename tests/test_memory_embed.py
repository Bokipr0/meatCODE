# Last updated: 2026-12-12 15:16 UTC · Claude (Sonnet 5.5) · NEW — unit tests for the memory service's bge-m3 embedding client against a localhost stub server. No real Ollama, no external network.
"""Run from the repo root:  python3 -m unittest tests.test_memory_embed -v"""
import json
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
from memory import constants as C  # noqa: E402
from memory.embed import OllamaEmbedder, validate_vector, vector_literal  # noqa: E402
from memory.errors import EmbeddingError, NotConfigured  # noqa: E402


def unit(i, dims=C.EMBED_DIM):
    v = [0.0] * dims
    v[i % dims] = 1.0
    return v


class Stub(BaseHTTPRequestHandler):
    mode = "ok"
    requests = []

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        Stub.requests.append((self.path, body))
        texts = body["input"]
        if Stub.mode == "short":
            out = {"embeddings": [unit(0)] * (len(texts) - 1)}
        elif Stub.mode == "dims":
            out = {"embeddings": [unit(0, 8) for _ in texts]}
        elif Stub.mode == "zero":
            out = {"embeddings": [[0.0] * C.EMBED_DIM for _ in texts]}
        elif Stub.mode == "nan":
            out = {"embeddings": [[float("nan")] + [0.0] * (C.EMBED_DIM - 1) for _ in texts]}
        elif Stub.mode == "html":
            self._send(b"<html>not json</html>")
            return
        else:
            out = {"embeddings": [unit(len(t)) for t in texts]}              # the index depends on the text, so ORDER can be checked
        self._send(json.dumps(out).encode())

    def _send(self, payload):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class Embedder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), Stub)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}"
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def setUp(self):
        Stub.mode, Stub.requests = "ok", []

    def test_returns_one_validated_vector_per_text_in_order_and_batches(self):
        emb = OllamaEmbedder(self.url, batch_size=2)
        texts = ["a", "bb", "ccc", "dddd", "eeeee"]
        vectors = emb.embed(texts)
        self.assertEqual([v.index(1.0) for v in vectors], [1, 2, 3, 4, 5])
        self.assertEqual([len(b["input"]) for _, b in Stub.requests], [2, 2, 1])
        self.assertEqual({p for p, _ in Stub.requests}, {"/api/embed"})
        self.assertEqual(Stub.requests[0][1]["model"], "bge-m3:latest")

    def test_bad_replies_are_refused(self):
        for mode in ("short", "dims", "zero", "nan", "html"):
            with self.subTest(mode):
                Stub.mode = mode
                with self.assertRaises(EmbeddingError):
                    OllamaEmbedder(self.url).embed(["x", "y"])

    def test_an_unreachable_service_is_an_embedding_error_that_does_not_echo_the_text(self):
        with self.assertRaises(EmbeddingError) as cm:
            OllamaEmbedder("http://127.0.0.1:9", timeout=2).embed(["a private sentence"])
        self.assertNotIn("private", str(cm.exception))

    def test_bad_input(self):
        emb = OllamaEmbedder(self.url)
        for texts in ([], "text", [""], ["ok", "  "], [1], None):
            with self.subTest(repr(texts)):
                with self.assertRaises(EmbeddingError):
                    emb.embed(texts)
        self.assertEqual(Stub.requests, [])

    def test_user_text_is_never_sent_to_a_non_local_host_unless_explicitly_allowed(self):
        with self.assertRaises(NotConfigured):
            OllamaEmbedder("https://embeddings.example.com")
        OllamaEmbedder("https://embeddings.example.com", allow_remote=True)         # constructing is fine; nothing is sent here
        OllamaEmbedder("http://localhost:11434")

    def test_vector_helpers(self):
        self.assertEqual(vector_literal([0.5, 1, -2.25]), "[0.5,1,-2.25]")
        for bad in (None, "x", [1.0] * 3, [True] * C.EMBED_DIM, ["a"] * C.EMBED_DIM, [float("inf")] + [0.0] * (C.EMBED_DIM - 1), [0.0] * C.EMBED_DIM):
            with self.subTest(repr(bad)[:30]):
                with self.assertRaises(EmbeddingError):
                    validate_vector(bad)
        self.assertEqual(len(validate_vector(unit(3))), C.EMBED_DIM)


if __name__ == "__main__":
    unittest.main()
