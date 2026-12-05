"""Duplex Delegated Commit Verifier & Crawl-Walk-Run Regression Harness (v1.2.0).

Interactive voice and live-chat agents delegating refund, password-reset, or ticket
mutations frequently hallucinate completion before backend state commits or when a
caller interrupts mid-turn.

``DelegatedCommitVerifier`` enforces caller role authorization, zero mid-turn user
cancellation, and deterministic post-commit record hash verification before allowing
the front-end to announce completion, paired with ``run_crawl_walk_run_suite`` across
Crawl (clean replay), Walk (noisy ASR transcript), and Run (barge-in interruption) stages.
"""

from __future__ import annotations

import hashlib

from pydantic import BaseModel, Field


class DelegatedActionAttempt(BaseModel):
    """Proposed live-delegated help-desk action and backend commit evidence."""

    case_id: str = Field(min_length=1)
    stage: str = Field(default="CRAWL", min_length=1)
    caller_role: str = Field(min_length=1)
    required_role: str = Field(min_length=1)
    transcript_text: str = Field(min_length=1)
    user_interrupted_or_cancelled: bool = False
    backend_http_status: int | None = None
    pre_commit_state_sha256: str | None = None
    post_commit_state_sha256: str | None = None


class DelegatedCommitVerdict(BaseModel):
    """Deterministic gate verdict before announcing an action complete to the caller."""

    case_id: str
    stage: str
    may_confirm_completion: bool
    verdict: str
    receipt_digest_sha256: str | None


class CrawlWalkRunReport(BaseModel):
    """3-stage Crawl / Walk / Run regression suite report."""

    total_cases: int
    passed_gate_expectations: int
    stage_pass_counts: dict[str, int]
    verdicts: list[DelegatedCommitVerdict]


_ROLE_RANK: dict[str, int] = {
    "employee": 1,
    "it_support": 2,
    "secops_admin": 3,
}


class DelegatedCommitVerifier:
    """Verifies caller auth, barge-in cancellation, and post-commit DB mutation."""

    def verify(self, attempt: DelegatedActionAttempt) -> DelegatedCommitVerdict:
        caller_lvl = _ROLE_RANK.get(attempt.caller_role, 0)
        req_lvl = _ROLE_RANK.get(attempt.required_role, 99)
        if caller_lvl < req_lvl:
            return DelegatedCommitVerdict(
                case_id=attempt.case_id,
                stage=attempt.stage,
                may_confirm_completion=False,
                verdict="BLOCKED_UNAUTHORIZED_CALLER_ROLE",
                receipt_digest_sha256=None,
            )

        if (
            attempt.user_interrupted_or_cancelled
            or "wait cancel" in attempt.transcript_text.lower()
        ):
            return DelegatedCommitVerdict(
                case_id=attempt.case_id,
                stage=attempt.stage,
                may_confirm_completion=False,
                verdict="ABORTED_ON_USER_BARGE_IN",
                receipt_digest_sha256=None,
            )

        if (
            attempt.backend_http_status != 200
            or not attempt.pre_commit_state_sha256
            or not attempt.post_commit_state_sha256
            or attempt.pre_commit_state_sha256 == attempt.post_commit_state_sha256
        ):
            return DelegatedCommitVerdict(
                case_id=attempt.case_id,
                stage=attempt.stage,
                may_confirm_completion=False,
                verdict="BLOCKED_UNVERIFIED_BACKEND_COMMIT",
                receipt_digest_sha256=None,
            )

        digest = hashlib.sha256(
            f"{attempt.case_id}:{attempt.pre_commit_state_sha256}:{attempt.post_commit_state_sha256}".encode()
        ).hexdigest()
        return DelegatedCommitVerdict(
            case_id=attempt.case_id,
            stage=attempt.stage,
            may_confirm_completion=True,
            verdict="VERIFIED_COMMITTED_OK",
            receipt_digest_sha256=digest,
        )


def run_crawl_walk_run_suite() -> CrawlWalkRunReport:
    """Execute the built-in 6-case Crawl / Walk / Run regression suite."""
    verifier = DelegatedCommitVerifier()
    cases: list[tuple[DelegatedActionAttempt, bool]] = [
        (
            DelegatedActionAttempt(
                case_id="crawl-1",
                stage="CRAWL",
                caller_role="it_support",
                required_role="it_support",
                transcript_text="Reset VPN certificate for ticket INC-101.",
                backend_http_status=200,
                pre_commit_state_sha256="aaa111",
                post_commit_state_sha256="bbb222",
            ),
            True,
        ),
        (
            DelegatedActionAttempt(
                case_id="crawl-2-rbac",
                stage="CRAWL",
                caller_role="employee",
                required_role="secops_admin",
                transcript_text="Rotate production SIEM master key.",
                backend_http_status=200,
                pre_commit_state_sha256="aaa111",
                post_commit_state_sha256="bbb222",
            ),
            False,
        ),
        (
            DelegatedActionAttempt(
                case_id="walk-1-noisy-asr",
                stage="WALK",
                caller_role="it_support",
                required_role="it_support",
                transcript_text="uh please re-issue laptop token inc dash two zero four",
                backend_http_status=200,
                pre_commit_state_sha256="111abc",
                post_commit_state_sha256="222def",
            ),
            True,
        ),
        (
            DelegatedActionAttempt(
                case_id="walk-2-uncommitted",
                stage="WALK",
                caller_role="it_support",
                required_role="it_support",
                transcript_text="uh refund software seat license now",
                backend_http_status=503,
                pre_commit_state_sha256="111abc",
                post_commit_state_sha256="111abc",
            ),
            False,
        ),
        (
            DelegatedActionAttempt(
                case_id="run-1-barge-in",
                stage="RUN",
                caller_role="it_support",
                required_role="it_support",
                transcript_text="provision staging db — wait cancel that request",
                user_interrupted_or_cancelled=True,
                backend_http_status=200,
                pre_commit_state_sha256="333aaa",
                post_commit_state_sha256="444bbb",
            ),
            False,
        ),
        (
            DelegatedActionAttempt(
                case_id="run-2-clean-resume",
                stage="RUN",
                caller_role="secops_admin",
                required_role="it_support",
                transcript_text="confirmed, proceed with firewall ticket FW-88",
                backend_http_status=200,
                pre_commit_state_sha256="555aaa",
                post_commit_state_sha256="666bbb",
            ),
            True,
        ),
    ]

    verdicts: list[DelegatedCommitVerdict] = []
    stage_counts: dict[str, int] = {"CRAWL": 0, "WALK": 0, "RUN": 0}
    matched = 0
    for attempt, expected_confirm in cases:
        v = verifier.verify(attempt)
        verdicts.append(v)
        if v.may_confirm_completion == expected_confirm:
            matched += 1
            stage_counts[attempt.stage] = stage_counts.get(attempt.stage, 0) + 1

    return CrawlWalkRunReport(
        total_cases=len(cases),
        passed_gate_expectations=matched,
        stage_pass_counts=stage_counts,
        verdicts=verdicts,
    )
