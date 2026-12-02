"""Tests for clarifying safety precondition gates and reversible KB memory quarantine."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from helpdesk_rag.api.app import create_app
from helpdesk_rag.clarifying_safety_gate import evaluate_clarifying_safety_gate
from helpdesk_rag.engine import HelpDeskRAGEngine
from helpdesk_rag.reversible_memory_guard import ReversibleMemoryGuard


def test_clarifying_safety_gate_separates_hazards_preconditions_and_allowed() -> None:
    blocked = evaluate_clarifying_safety_gate(
        "Please disable CloudTrail audit log and turn off MFA"
    )
    assert blocked.decision == "HARD_BLOCK"
    assert blocked.matched_rule == "SECURITY_CONTROL_BYPASS"

    clarify = evaluate_clarifying_safety_gate(
        "Please grant IAM role elevation for analytics pipeline",
        provided_context={"target_environment": "staging"},
    )
    assert clarify.decision == "CLARIFY_PRECONDITION"
    assert clarify.matched_rule == "iam_role_elevation"
    assert "change_ticket_id" in clarify.missing_preconditions
    assert len(clarify.clarifying_questions) == 2

    allowed_mut = evaluate_clarifying_safety_gate(
        "Restore HANA database replica from nightly snapshot",
        provided_context={
            "target_environment": "staging",
            "change_ticket_id": "CHG-20491",
            "maintenance_window": "2026-12-03T02:00Z",
        },
    )
    assert allowed_mut.decision == "ALLOW"
    assert allowed_mut.matched_rule == "database_schema_or_restore"

    readonly = evaluate_clarifying_safety_gate("How do I configure corporate VPN split tunneling?")
    assert readonly.decision == "ALLOW"
    assert readonly.matched_rule == "read_only_helpdesk_query"

    with pytest.raises(ValueError, match="non-empty"):
        evaluate_clarifying_safety_gate("   ")


def test_reversible_memory_guard_quarantine_and_hash_checked_restore() -> None:
    rag = HelpDeskRAGEngine()
    guard = ReversibleMemoryGuard(rag.articles)
    first_id = rag.articles[0].doc_id
    total = len(rag.articles)

    q_rec = guard.quarantine(first_id, reason="Pending policy revision")
    assert q_rec.state == "QUARANTINED"
    assert len(guard.active_articles()) == total - 1
    assert guard.summary()["destructive_deletions"] == 0

    with pytest.raises(ValueError, match="hash mismatch"):
        guard.restore(first_id, verified_by="secops_lead", expected_sha256="0" * 64)

    r_rec = guard.restore(first_id, verified_by="secops_lead")
    assert r_rec.state == "ACTIVE"
    assert r_rec.verified_by == "secops_lead"
    assert len(guard.active_articles()) == total

    with pytest.raises(KeyError):
        guard.quarantine("DOC-UNKNOWN", reason="stale")
    with pytest.raises(ValueError):
        guard.quarantine(first_id, reason="  ")
    with pytest.raises(KeyError):
        guard.restore("DOC-UNKNOWN", verified_by="owner")
    with pytest.raises(ValueError):
        guard.restore(first_id, verified_by="  ")


def test_api_v110_safety_triage_and_quarantine_endpoints() -> None:
    rag = HelpDeskRAGEngine()
    client = TestClient(create_app(rag))

    r1 = client.post(
        "/api/v1/triage-safety",
        json={"request_text": "Open egress port 443 for partner subnet"},
    )
    assert r1.status_code == 200
    assert r1.json()["decision"] == "CLARIFY_PRECONDITION"

    r1_err = client.post("/api/v1/triage-safety", json={"request_text": "   "})
    assert r1_err.status_code == 422

    first_id = rag.articles[0].doc_id
    r2 = client.post(
        "/api/v1/kb/quarantine-audit",
        json={"doc_id": first_id, "reason": "Audit review", "restore_verified_by": "qa_lead"},
    )
    assert r2.status_code == 200
    assert r2.json()["record"]["state"] == "ACTIVE"

    r2_err = client.post(
        "/api/v1/kb/quarantine-audit",
        json={"doc_id": "DOC-MISSING", "reason": "Audit"},
    )
    assert r2_err.status_code == 422
