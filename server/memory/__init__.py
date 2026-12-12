# Last updated: 2026-12-12 14:51 UTC · Claude (Sonnet 5.5) · NEW — per-user memory service package (flag: user_memory, off by default; nothing imports this yet)
"""Per-user memory service for the MeatCODE Oracle. See AGENT_BRIEF.md and db/migrations/0045_memory_service.sql.

Nothing in the server imports this package yet (routes are deliverable 3, Oracle integration deliverable 4), so merging it changes no behaviour.
"""
from .errors import (ConsentError, DistillationError, EmbeddingError, InvalidInput, InvalidState, MemoryServiceError,
                     NotConfigured, NotFound)
from .service import MemoryService

__all__ = ["MemoryService", "MemoryServiceError", "InvalidInput", "ConsentError", "NotFound", "InvalidState", "NotConfigured",
           "DistillationError", "EmbeddingError"]
