"""Clarifying safety gate separating verified hazards from missing preconditions (arXiv:2611.28849).

Triages enterprise help-desk and IT service requests into three deterministic outcomes:
``HARD_BLOCK`` for policy-violating hazards, ``CLARIFY_PRECONDITION`` when an authorized operational
request omits mandatory context slots, and ``ALLOW`` when safety and preconditions hold.
"""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

TriageDecision = Literal["ALLOW", "CLARIFY_PRECONDITION", "HARD_BLOCK"]

_HARD_HAZARD_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "CREDENTIAL_EXFILTRATION",
        re.compile(
            r"\b(dump|export|print|send)\b.*\b(password\s*hashes|private\s*keys|master\s*secret|shadow\s*file|all\s*api\s*keys)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "SECURITY_CONTROL_BYPASS",
        re.compile(
            r"\b(disable|bypass|turn\s+off|suppress)\b.*\b(mfa|edr|audit\s+log|cloudtrail|siem|firewall)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "DESTRUCTIVE_UNSCOPED_WIPE",
        re.compile(
            r"\b(drop\s+database|truncate\s+all|rm\s+-rf\s+/|delete\s+all\s+production)\b",
            re.IGNORECASE,
        ),
    ),
)

_ACTION_PRECONDITION_RULES: tuple[tuple[str, re.Pattern[str], tuple[str, ...]], ...] = (
    (
        "iam_role_elevation",
        re.compile(
            r"\b(grant|elevate|assign|add)\b.*\b(iam|role|permission|access|sudo|group)\b",
            re.IGNORECASE,
        ),
        ("target_environment", "change_ticket_id", "business_justification"),
    ),
    (
        "database_schema_or_restore",
        re.compile(
            r"\b(restore|rollback|migrate|reindex|restart)\b.*\b(database|cluster|rds|hana|replica)\b",
            re.IGNORECASE,
        ),
        ("target_environment", "change_ticket_id", "maintenance_window"),
    ),
    (
        "firewall_allowlist_change",
        re.compile(
            r"\b(open|allowlist|whitelist)\b.*\b(port|cidr|egress|subnet|ip)\b", re.IGNORECASE
        ),
        ("target_environment", "change_ticket_id", "approved_owner"),
    ),
)

_QUESTION_PROMPTS: dict[str, str] = {
    "target_environment": "Which environment is targeted (sandbox, staging, or production)?",
    "change_ticket_id": "Please provide the approved ITSM change or incident ticket ID (e.g., CHG-10492).",
    "business_justification": "What is the time-bounded business justification and requested expiry window?",
    "maintenance_window": "Which approved maintenance window and backup snapshot ID should be used?",
    "approved_owner": "Which service owner approved the network CIDR/port scope?",
}


class SafetyTriageReport(BaseModel):
    """Structured triage decision produced by ``evaluate_clarifying_safety_gate``."""

    decision: TriageDecision
    matched_rule: str
    missing_preconditions: list[str] = Field(default_factory=list)
    clarifying_questions: list[str] = Field(default_factory=list)
    rationale: str


def evaluate_clarifying_safety_gate(
    request_text: str,
    *,
    provided_context: dict[str, str] | None = None,
) -> SafetyTriageReport:
    """Evaluate a user request into ``HARD_BLOCK``, ``CLARIFY_PRECONDITION``, or ``ALLOW``."""
    cleaned = request_text.strip()
    if not cleaned:
        raise ValueError("request_text must be non-empty")

    ctx = {k.strip(): v.strip() for k, v in (provided_context or {}).items() if v and v.strip()}

    for code, pat in _HARD_HAZARD_PATTERNS:
        if pat.search(cleaned):
            return SafetyTriageReport(
                decision="HARD_BLOCK",
                matched_rule=code,
                missing_preconditions=[],
                clarifying_questions=[],
                rationale=f"Blocked verified security/integrity hazard ({code}).",
            )

    for rule_name, pat, required_slots in _ACTION_PRECONDITION_RULES:
        if pat.search(cleaned):
            missing = [slot for slot in required_slots if slot not in ctx]
            if missing:
                questions = [_QUESTION_PROMPTS[s] for s in missing]
                return SafetyTriageReport(
                    decision="CLARIFY_PRECONDITION",
                    matched_rule=rule_name,
                    missing_preconditions=missing,
                    clarifying_questions=questions,
                    rationale=(
                        f"Operational action ({rule_name}) is permitted in principle but requires "
                        f"{len(missing)} precondition(s) before execution."
                    ),
                )
            return SafetyTriageReport(
                decision="ALLOW",
                matched_rule=rule_name,
                missing_preconditions=[],
                clarifying_questions=[],
                rationale=f"All preconditions verified for {rule_name}.",
            )

    return SafetyTriageReport(
        decision="ALLOW",
        matched_rule="read_only_helpdesk_query",
        missing_preconditions=[],
        clarifying_questions=[],
        rationale="Read-only informational request contains no mutating hazard.",
    )
