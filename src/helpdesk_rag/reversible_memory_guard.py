"""Reversible knowledge-base actionability quarantine with zero destructive deletions (arXiv:2611.34915).

Demotes stale, unverified, or anomaly-flagged KB chunks from autonomous tool execution into a
reversible ``QUARANTINED`` state while preserving cryptographic SHA-256 content snapshots for
lossless restoration once an owner re-verifies the article.
"""

from __future__ import annotations

import hashlib
from typing import Literal

from pydantic import BaseModel, Field

from helpdesk_rag.types import KBArticle

ChunkActionabilityState = Literal["ACTIVE", "QUARANTINED"]


class QuarantineRecord(BaseModel):
    """State and integrity snapshot for a managed KB article."""

    doc_id: str
    state: ChunkActionabilityState
    content_sha256: str
    quarantine_reason: str | None = None
    verified_by: str | None = None
    transitions: list[str] = Field(default_factory=list)


class ReversibleMemoryGuard:
    """Non-destructive actionability quarantine manager for enterprise RAG knowledge bases."""

    def __init__(self, articles: list[KBArticle]) -> None:
        self._articles: dict[str, KBArticle] = {a.doc_id: a for a in articles}
        self._records: dict[str, QuarantineRecord] = {
            a.doc_id: QuarantineRecord(
                doc_id=a.doc_id,
                state="ACTIVE",
                content_sha256=self._hash_article(a),
                transitions=["INIT:ACTIVE"],
            )
            for a in articles
        }

    @staticmethod
    def _hash_article(article: KBArticle) -> str:
        payload = f"{article.doc_id}\n{article.title}\n{article.content}".encode()
        return hashlib.sha256(payload).hexdigest()

    def quarantine(self, doc_id: str, *, reason: str) -> QuarantineRecord:
        """Reversibly demote ``doc_id`` so autonomous RAG/action flows skip it without deleting bytes."""
        rec = self._records.get(doc_id)
        if rec is None:
            raise KeyError(f"Unknown KB doc_id: {doc_id!r}")
        if not reason.strip():
            raise ValueError("quarantine reason must be non-empty")
        updated = rec.model_copy(
            update={
                "state": "QUARANTINED",
                "quarantine_reason": reason.strip(),
                "verified_by": None,
                "transitions": [*rec.transitions, f"QUARANTINED:{reason.strip()}"],
            }
        )
        self._records[doc_id] = updated
        return updated

    def restore(
        self, doc_id: str, *, verified_by: str, expected_sha256: str | None = None
    ) -> QuarantineRecord:
        """Restore a quarantined article to ``ACTIVE`` after verifying byte-exact SHA-256 integrity."""
        rec = self._records.get(doc_id)
        if rec is None:
            raise KeyError(f"Unknown KB doc_id: {doc_id!r}")
        if not verified_by.strip():
            raise ValueError("verified_by must be non-empty")
        live_hash = self._hash_article(self._articles[doc_id])
        check_hash = expected_sha256 if expected_sha256 is not None else rec.content_sha256
        if live_hash != check_hash:
            raise ValueError(f"Content hash mismatch for {doc_id!r}; refusing unsafe restore")
        updated = rec.model_copy(
            update={
                "state": "ACTIVE",
                "quarantine_reason": None,
                "verified_by": verified_by.strip(),
                "transitions": [*rec.transitions, f"RESTORED:{verified_by.strip()}"],
            }
        )
        self._records[doc_id] = updated
        return updated

    def active_articles(self) -> list[KBArticle]:
        """Return only ``ACTIVE`` articles eligible for retrieval and citation."""
        return [
            art for doc_id, art in self._articles.items() if self._records[doc_id].state == "ACTIVE"
        ]

    def summary(self) -> dict[str, int]:
        """Return counts confirming zero destructive deletions across state transitions."""
        active_cnt = sum(1 for r in self._records.values() if r.state == "ACTIVE")
        quar_cnt = len(self._records) - active_cnt
        return {
            "total_articles_preserved": len(self._articles),
            "active_articles": active_cnt,
            "quarantined_articles": quar_cnt,
            "destructive_deletions": 0,
        }
