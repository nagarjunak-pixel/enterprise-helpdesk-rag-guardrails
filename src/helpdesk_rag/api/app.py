"""FastAPI endpoints for governed enterprise help-desk RAG, refusal thresholds & acceptance suite."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field

from helpdesk_rag import __version__
from helpdesk_rag.acceptance import run_acceptance_suite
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
from helpdesk_rag.demo import run_demo_scenarios
from helpdesk_rag.engine import HelpDeskRAGEngine
from helpdesk_rag.kernels import backend_name, benchmark_kernels
from helpdesk_rag.reversible_memory_guard import ReversibleMemoryGuard
from helpdesk_rag.types import (
    AcceptanceSuiteReport,
    HelpDeskTicketRequest,
    HelpDeskTicketResponse,
    KBArticle,
)


class SafetyTriageRequest(BaseModel):
    request_text: str = Field(..., min_length=1)
    provided_context: dict[str, str] = Field(default_factory=dict)


class QuarantineAuditRequest(BaseModel):
    doc_id: str = Field(..., min_length=1)
    reason: str = Field(..., min_length=1)
    restore_verified_by: str | None = None


def create_app(engine: HelpDeskRAGEngine | None = None) -> FastAPI:
    rag = engine if engine is not None else HelpDeskRAGEngine()
    api = FastAPI(
        title="Enterprise Help-Desk RAG & Guardrails System",
        version=__version__,
        description="Hybrid BM25 + Cosine + RRF Help-Desk RAG with Code-Enforced Low-Confidence Refusal & Automated Acceptance Suite",
    )
    api.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @api.get("/health")
    def health() -> dict[str, str]:
        return {
            "status": "ok",
            "service": "enterprise-helpdesk-rag-guardrails",
            "version": __version__,
            "backend": backend_name(),
        }

    @api.get("/metrics", response_class=PlainTextResponse)
    def metrics() -> str:
        lines = [
            "# HELP helpdesk_rag_queries_total Total help-desk tickets processed",
            "# TYPE helpdesk_rag_queries_total counter",
            f"helpdesk_rag_queries_total {rag.total_queries}",
            "# HELP helpdesk_rag_answered_total Total grounded answers returned",
            "# TYPE helpdesk_rag_answered_total counter",
            f"helpdesk_rag_answered_total {rag.total_answered}",
            "# HELP helpdesk_rag_refused_total Total code-enforced refusals",
            "# TYPE helpdesk_rag_refused_total counter",
            f"helpdesk_rag_refused_total {rag.total_refused}",
            "# HELP helpdesk_rag_injections_blocked_total Total prompt injections blocked",
            "# TYPE helpdesk_rag_injections_blocked_total counter",
            f"helpdesk_rag_injections_blocked_total {rag.total_injections_blocked}",
        ]
        return "\n".join(lines) + "\n"

    @api.get("/api/v1/kb", response_model=list[KBArticle])
    def list_kb() -> list[KBArticle]:
        return rag.articles

    @api.post("/api/v1/ask", response_model=HelpDeskTicketResponse)
    def ask_ep(req: HelpDeskTicketRequest) -> HelpDeskTicketResponse:
        return rag.answer_ticket(req)

    @api.get("/api/v1/acceptance", response_model=AcceptanceSuiteReport)
    def acceptance_ep() -> AcceptanceSuiteReport:
        return run_acceptance_suite(rag)

    @api.get("/api/v1/demo")
    def demo_ep() -> dict[str, Any]:
        return run_demo_scenarios()

    @api.get("/api/v1/bench")
    def bench_ep(num_docs: int = 5000, dim: int = 128) -> dict[str, float | int | str]:
        return benchmark_kernels(num_docs=num_docs, dim=dim)

    @api.post("/api/v1/triage-safety", response_model=SafetyTriageReport)
    def triage_safety_ep(req: SafetyTriageRequest) -> SafetyTriageReport:
        try:
            return evaluate_clarifying_safety_gate(
                req.request_text, provided_context=req.provided_context
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @api.post("/api/v1/kb/quarantine-audit")
    def quarantine_audit_ep(req: QuarantineAuditRequest) -> dict[str, Any]:
        guard = ReversibleMemoryGuard(rag.articles)
        try:
            rec = guard.quarantine(req.doc_id, reason=req.reason)
            if req.restore_verified_by is not None:
                rec = guard.restore(req.doc_id, verified_by=req.restore_verified_by)
        except (KeyError, ValueError) as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"record": rec.model_dump(), "summary": guard.summary()}

    @api.post("/api/v1/verify-delegation", response_model=DelegatedCommitVerdict)
    def verify_delegation_ep(req: DelegatedActionAttempt) -> DelegatedCommitVerdict:
        return DelegatedCommitVerifier().verify(req)

    @api.get("/api/v1/crawl-walk-run", response_model=CrawlWalkRunReport)
    def crawl_walk_run_ep() -> CrawlWalkRunReport:
        return run_crawl_walk_run_suite()

    return api


app = create_app()
