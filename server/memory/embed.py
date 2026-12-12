# Last updated: 2026-12-10 18:50 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: bge-m3 embedding (local Ollama, same pattern as server/lightrag_retrieval.py)
"""bge-m3 embeddings (1024 dimensions) for accepted facts and for the task text used to rank snippets.

Uses the same local Ollama endpoint and model name as server/lightrag_retrieval.py (OLLAMA_EMBED_URL, default
http://127.0.0.1:11434, model "bge-m3:latest"), so memory vectors and the shared graph's vectors live in the same space.
A user's fact text goes to that endpoint, so a NON-local host is refused unless the caller explicitly allows it: sending personal
text to a third-party service would have to be covered by the consent text first.
"""
import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request

from . import constants as C
from .errors import EmbeddingError, NotConfigured

_LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


def validate_vector(values):
    if (not isinstance(values, (list, tuple)) or len(values) != C.EMBED_DIM
            or not all(isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x) for x in values)):
        raise EmbeddingError("embedding is not %d finite numbers" % C.EMBED_DIM)
    if sum(x * x for x in values) < 1e-8:
        raise EmbeddingError("embedding is the zero vector")
    return [float(x) for x in values]


def vector_literal(values):
    """pgvector text form, e.g. '[0.1,0.2,...]' (bound as a parameter and cast with ::vector, never formatted into SQL)."""
    return "[" + ",".join(format(x, ".9g") for x in values) + "]"


class OllamaEmbedder:
    def __init__(self, url=None, model="bge-m3:latest", *, timeout=20, allow_remote=False, batch_size=16):
        self.url = (url or os.environ.get("OLLAMA_EMBED_URL") or "http://127.0.0.1:11434").rstrip("/")
        self.model, self.timeout, self.batch_size = model, timeout, batch_size
        host = (urllib.parse.urlsplit(self.url).hostname or "").lower()
        if host not in _LOCAL_HOSTS and not allow_remote:
            raise NotConfigured("embedding host is not local; user text must not leave the machine without explicit approval")

    def embed(self, texts):
        """Return one validated 1024-d vector per text, in order."""
        if not isinstance(texts, (list, tuple)) or not texts or not all(isinstance(t, str) and t.strip() for t in texts):
            raise EmbeddingError("texts must be a non-empty list of non-empty strings")
        out = []
        for i in range(0, len(texts), self.batch_size):
            batch = list(texts[i:i + self.batch_size])
            request = urllib.request.Request(
                self.url + "/api/embed",
                data=json.dumps({"model": self.model, "input": batch, "truncate": False}).encode(),
                headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    data = json.load(response)
            except (urllib.error.URLError, OSError, ValueError) as exc:
                raise EmbeddingError("embedding service unavailable: " + type(exc).__name__) from None
            vectors = data.get("embeddings") if isinstance(data, dict) else None
            if not isinstance(vectors, list) or len(vectors) != len(batch):
                raise EmbeddingError("embedding service returned the wrong number of vectors")
            out.extend(validate_vector(v) for v in vectors)
        return out
