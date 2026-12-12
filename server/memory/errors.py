# Last updated: 2026-12-10 18:00 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service: exception types
"""Exceptions of the memory service. Messages carry ids and short reasons only, never user text."""


class MemoryServiceError(Exception):
    """Base class. (Not called MemoryError: that is a Python built-in.)"""
    code = "error"


class InvalidInput(MemoryServiceError, ValueError):
    """The caller passed something that can never be valid (bad id, empty text, unknown category...)."""
    code = "invalid_input"


class ConsentError(MemoryServiceError):
    """A consent rule is not met (unknown policy version, unsupported source, retention beyond the limit...)."""
    code = "consent"


class NotFound(MemoryServiceError):
    """The row does not exist FOR THIS USER (another user's id looks exactly the same)."""
    code = "not_found"


class InvalidState(MemoryServiceError):
    """The operation is not allowed in the row's current state (already committed, expired, deleted...)."""
    code = "invalid_state"


class NotConfigured(MemoryServiceError):
    """A required part is not configured (policy versions, distiller, embedder). The service fails closed."""
    code = "not_configured"


class DistillationError(MemoryServiceError):
    """The distillation step failed or returned something unusable."""
    code = "distillation"


class EmbeddingError(MemoryServiceError):
    """The embedding step failed or returned an invalid vector."""
    code = "embedding"
