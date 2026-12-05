"""Enterprise Help-Desk Hybrid RAG & Guardrails System (v1.2.0)."""

from __future__ import annotations

from helpdesk_rag.clarifying_safety_gate import (
    SafetyTriageReport,
    evaluate_clarifying_safety_gate,
)
from helpdesk_rag.delegated_commit_verifier import (
    CrawlWalkRunReport,
    DelegatedActionAttempt,
    DelegatedCommitVerdict,
    DelegatedCommitVerifier,
    run_crawl_walk_run_suite,
)
from helpdesk_rag.reversible_memory_guard import (
    QuarantineRecord,
    ReversibleMemoryGuard,
)

__version__ = "1.2.0"

__all__ = [
    "CrawlWalkRunReport",
    "DelegatedActionAttempt",
    "DelegatedCommitVerdict",
    "DelegatedCommitVerifier",
    "QuarantineRecord",
    "ReversibleMemoryGuard",
    "SafetyTriageReport",
    "__version__",
    "evaluate_clarifying_safety_gate",
    "run_crawl_walk_run_suite",
]
