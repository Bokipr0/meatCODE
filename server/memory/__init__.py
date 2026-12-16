# Last updated: 2026-12-16 UTC · Codex · account-authenticated onboarding routes are feature-gated by `user_memory`.
"""Per-user memory service for the MeatCODE Oracle. Schema is db/migrations/0047_memory_service.sql.

The authenticated onboarding and profile APIs live in memory.http.
"""
from .errors import (ConsentError, DistillationError, EmbeddingError, InvalidInput, InvalidState, MemoryServiceError,
                     NotConfigured, NotFound)
from .service import MemoryService

__all__ = ["MemoryService", "MemoryServiceError", "InvalidInput", "ConsentError", "NotFound", "InvalidState", "NotConfigured",
           "DistillationError", "EmbeddingError"]
