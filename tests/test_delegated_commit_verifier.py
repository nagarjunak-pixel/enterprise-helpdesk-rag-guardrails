"""Tests for DelegatedCommitVerifier and Crawl-Walk-Run suite (v1.2.0)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from helpdesk_rag import (
    DelegatedActionAttempt,
    DelegatedCommitVerifier,
    run_crawl_walk_run_suite,
)
from helpdesk_rag.api.app import create_app


def test_delegated_commit_verifier_and_crawl_walk_run_suite() -> None:
    report = run_crawl_walk_run_suite()
    assert report.total_cases == 6
    assert report.passed_gate_expectations == 6
    assert report.stage_pass_counts == {"CRAWL": 2, "WALK": 2, "RUN": 2}

    verifier = DelegatedCommitVerifier()
    unchanged = verifier.verify(
        DelegatedActionAttempt(
            case_id="same-hash",
            caller_role="it_support",
            required_role="it_support",
            transcript_text="update ticket",
            backend_http_status=200,
            pre_commit_state_sha256="abc",
            post_commit_state_sha256="abc",
        )
    )
    assert unchanged.may_confirm_completion is False
    assert unchanged.verdict == "BLOCKED_UNVERIFIED_BACKEND_COMMIT"


def test_delegation_fastapi_endpoints() -> None:
    client = TestClient(create_app())
    cwr = client.get("/api/v1/crawl-walk-run")
    assert cwr.status_code == 200
    assert cwr.json()["passed_gate_expectations"] == 6

    ok = client.post(
        "/api/v1/verify-delegation",
        json={
            "case_id": "api-1",
            "caller_role": "secops_admin",
            "required_role": "it_support",
            "transcript_text": "Rotate VPN cert",
            "backend_http_status": 200,
            "pre_commit_state_sha256": "h1",
            "post_commit_state_sha256": "h2",
        },
    )
    assert ok.status_code == 200
    assert ok.json()["may_confirm_completion"] is True
