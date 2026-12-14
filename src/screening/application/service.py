"""유스케이스: 심사 시작 / dossier 조회 / 승인. presentation과 워크플로 사이의 얇은 층.

모든 조회·재개는 _ensure_owner를 먼저 통과해야 한다 (D15, IDOR 방지).
심사가 LangGraph로 돈다는 것은 모른다. WorkflowPort와 WorkflowSnapshot만 쓴다.
"""
import asyncio
import logging
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from src.screening.application.documents import (
    document_labels,
    fact_counts,
    label_citations,
    label_review,
)
from src.screening.domain.policies import open_issues, open_preferred
from src.screening.domain.repository.thread_owner_repository import (
    ThreadOwnerRepository,
    ThreadRecord,
)
from src.screening.domain.service.ports import (
    ResumeSourcePort,
    WorkflowPort,
    WorkflowSnapshot,
)
from src.screening.domain.state import ScreeningContext
from src.shared.core.exceptions import NotAwaitingApproval, ThreadNotFound

logger = logging.getLogger(__name__)

@dataclass(frozen=True)
class ScreenCommand:
    candidate_alias: str
    target_role: str
    resume_files: list[str]
    declared_years_of_exp: float | None
    desired_salary: int | None
    available_in_weeks: int | None
    application_source: str = "form"  # 'resume' = 지원서 없이 이력서에서 추출
    document_kinds: list[str] | None = None  # resume_files와 같은 순서의 서류 종류 (접수함이 파일 이름에서 읽음)


@dataclass
class ScreeningService:
    workflow: WorkflowPort
    owners: ThreadOwnerRepository
    resume_source: ResumeSourcePort | None = None  # 원본 파일 바로가기 주소용 (내용은 읽지 않음)
    _tasks: dict[str, asyncio.Task] = field(default_factory=dict)
    _failed: dict[str, str] = field(default_factory=dict)  # thread_id → 오류 코드 (원문 아님)
    inbox_poller: object | None = None  # Drive 접수함 감시 (켜져 있을 때만). 화면에 상태 표시용

    async def _ensure_owner(self, thread_id: str, user_id: str) -> ThreadRecord:
        record = await self.owners.get(thread_id)
        if record is None or record.owner_id != user_id:
            raise ThreadNotFound()  # 남의 것도 '없음'으로 (존재 여부 노출 금지)
        return record

    # ── POST /v1/candidate/screen ──
    async def screen(self, user_id: str, cmd: ScreenCommand) -> str:
        thread_id = str(uuid.uuid4())  # 서버가 만든다. 클라이언트가 정하지 않음
        await self.owners.create(thread_id, user_id, cmd.candidate_alias)
        state = {
            "candidate_ref": cmd.candidate_alias,
            "resume_files": cmd.resume_files,
            "document_kinds": cmd.document_kinds or [],
            "candidate_alias": cmd.candidate_alias,
            "target_role": cmd.target_role,
            "years_of_exp": cmd.declared_years_of_exp,
            "application_source": cmd.application_source,
            "available_in_weeks": cmd.available_in_weeks,
        }
        context = ScreeningContext(desired_salary=cmd.desired_salary)  # 상태·체크포인트에 안 남음
        self._tasks[thread_id] = asyncio.create_task(self._run(thread_id, state, context))
        return thread_id

    async def _run(self, thread_id: str, state: dict, context: ScreeningContext) -> None:
        try:
            await self.workflow.start(thread_id, state, context)
        except Exception as e:  # noqa: BLE001 — 원문 대신 예외 타입 이름만 기록
            self._failed[thread_id] = type(e).__name__
            logger.error("screening failed thread=%s error=%s", thread_id, type(e).__name__)
        finally:
            self._tasks.pop(thread_id, None)

    # ── GET /v1/candidate/{thread_id}/dossier ──
    async def get_dossier(self, user_id: str, thread_id: str) -> dict:
        record = await self._ensure_owner(thread_id, user_id)
        snapshot = await self.workflow.snapshot(thread_id)
        dossier = build_dossier(thread_id, snapshot, self._failed.get(thread_id), self._view_url)
        dossier["applied_at"] = record.created_at.replace(microsecond=0)  # 접수(심사 요청) 시각 — 서버가 기록
        return dossier

    async def list_threads(self, user_id: str) -> list[dict]:
        rows = await self.owners.list_by_owner(user_id)
        return [await self.get_dossier(user_id, r.thread_id) for r in rows]

    async def alias_order(self, user_id: str) -> list[str]:
        """이 사용자의 가명 코드, 접수 순서(오래된 것부터). 화면 표시 이름 배정용."""
        rows = await self.owners.list_by_owner(user_id)
        return [r.candidate_alias for r in sorted(rows, key=lambda r: r.created_at)]

    # ── POST /v1/candidate/{thread_id}/approval ──
    async def approve(self, user_id: str, thread_id: str, answer: dict) -> dict:
        await self._ensure_owner(thread_id, user_id)
        snapshot = await self.workflow.snapshot(thread_id)
        if not snapshot.awaiting_approval:  # 이미 승인했거나 아직 심사 중 → 이중 승인 방지
            raise NotAwaitingApproval()
        await self.workflow.resume_approval(thread_id, answer)
        return build_dossier(thread_id, await self.workflow.snapshot(thread_id), None, self._view_url)

    @property
    def _view_url(self) -> Callable[[str], str | None] | None:
        return self.resume_source.view_url if self.resume_source else None

    async def wait(self, thread_id: str) -> None:
        """테스트용: 백그라운드 심사가 끝날 때까지 기다린다."""
        task = self._tasks.get(thread_id)
        if task:
            await asyncio.gather(task, return_exceptions=True)


def _status(snapshot: WorkflowSnapshot, failed: str | None) -> str:
    values = snapshot.values
    if failed:
        return "failed"
    if snapshot.awaiting_approval:
        return "awaiting_approval"
    if snapshot.running:
        return "running"
    approval = values.get("approval") or {}
    if approval.get("action") == "reject":
        return "rejected"
    if values.get("notion_url"):
        return "published"
    if approval.get("action") == "approve":
        return "approved"  # 승인됐지만 발행 실패 (errors 참고)
    return "running" if not values.get("final_decision") else "awaiting_approval"


def build_dossier(
    thread_id: str,
    snapshot: WorkflowSnapshot,
    failed: str | None,
    view_url: Callable[[str], str | None] | None = None,
) -> dict:
    """화면·API용 요약. 모든 숫자는 상태에서 계산한다 (LLM이 화면 문구를 만들지 않음).

    view_url: 파일 참조 → 원본 열람 주소. 서류 이름(documents)과 같은 순서로 document_links를 만든다.
    """
    v = snapshot.values
    conflicts = v.get("conflict_reasons", [])
    peer = v.get("peer_critique") or {}
    facts = v.get("resume_facts") or {}
    refs = v.get("resume_files") or []
    kinds = v.get("document_kinds") or None
    documents = document_labels(refs, kinds)
    cited_facts = label_citations(facts.get("facts"), refs, kinds)
    return {
        "thread_id": thread_id,
        "candidate_alias": v.get("candidate_alias"),
        "target_role": v.get("target_role"),
        "years_of_exp": v.get("years_of_exp"),
        "available_in_weeks": v.get("available_in_weeks"),
        "application_source": v.get("application_source", "form"),
        "status": _status(snapshot, failed),
        "current_step": snapshot.step_label,
        "ai_recommendation": v.get("final_decision"),
        "approved_decision": (v.get("approval") or {}).get("decision"),
        "is_consensus": v.get("is_consensus"),
        "reconciliation_attempts": v.get("reconciliation_attempts", 0),
        "salary_position": (v.get("salary_check") or {}).get("position"),
        "salary_band_level": (v.get("salary_check") or {}).get("band_level"),
        "tech_review": label_review(peer.get("tech") or v.get("tech_review"), refs, kinds),
        "hr_review": label_review(peer.get("hr") or v.get("hr_review"), refs, kinds),
        "documents": documents,
        "document_fact_counts": fact_counts(cited_facts, len(documents)),
        "document_links": [view_url(r) if view_url else None for r in refs],
        "facts": cited_facts,
        "portfolio_fact_count": sum((f["doc"] or 0) >= 1 for f in cited_facts),
        "missing": facts.get("missing", []),
        "injection_flag_count": len(facts.get("injection_flags", [])),
        "conflicts": label_citations(conflicts, refs, kinds),
        "open_issues": label_citations(open_issues(v), refs, kinds) if conflicts else [],
        "open_preferred": label_citations(open_preferred(v), refs, kinds) if conflicts else [],
        "interview_questions": v.get("interview_questions", []),
        "notion_url": v.get("notion_url"),
        "errors": v.get("errors", []),
        "failed_reason": failed,
    }
