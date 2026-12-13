"""Jinja2 화면. 데이터는 JSON API와 같은 service(dossier)에서 가져온다 → 화면 숫자는 모두 상태에서 계산.

데모 로그인: /demo/login?user=alice → demo_user 쿠키. (실제 인증 아님)
"""
import json
from datetime import timedelta, timezone
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Form, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from src.screening.application.service import ScreenCommand
from src.screening.presentation.dependencies import (
    USER_PATTERN,
    CurrentUser,
    Service,
)
from src.shared.core.config import get_settings

TEMPLATES = Jinja2Templates(directory=Path(__file__).resolve().parents[1] / "templates")
router = APIRouter(include_in_schema=False)
KST = timezone(timedelta(hours=9))

DECISION_LABELS = {
    "PASS": "합격 권고",
    "CONDITIONAL": "조건부 합격 권고",
    "HOLD": "보류 권고",
    "REJECT": "불합격 권고",
    "UNRESOLVED": "미합의",
}
STATUS_LABELS = {
    "running": "심사 중",
    "awaiting_approval": "승인 대기",
    "approved": "승인됨 (발행 실패)",
    "published": "발행됨",
    "rejected": "반려됨",
    "failed": "실패",
}
SALARY_LABELS = {
    "below": "희망 연봉이 밴드 하단 미만",
    "within": "희망 연봉이 밴드 안",
    "above": "희망 연봉이 밴드 상단 초과",
    "unknown": "처우 확인 불가 (밴드 조회 실패)",
    "not_provided": "희망 연봉 미제시 — 처우 협의 단계에서 확인",
}
SOURCE_LABELS = {"tech": "실무 리드", "hr": "HR", "reconcile": "합의 조정", "system": "자동 검사"}
TEMPLATES.env.globals.update(
    decision_labels=DECISION_LABELS,
    status_labels=STATUS_LABELS,
    salary_labels=SALARY_LABELS,
    source_labels=SOURCE_LABELS,
)


def _synthetic_applications() -> dict[str, dict]:
    """합성 지원서 목록. RESUME_SOURCE=drive면 Drive에 올린 지원자만, 파일 참조는 Drive 파일 ID로."""
    settings = get_settings()
    folder = settings.data_dir / "applications"
    apps = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}
    if settings.resume_source != "drive":
        return apps
    drive_ids = json.loads(settings.drive_files_path.read_text()) if settings.drive_files_path.is_file() else {}
    return {k: {**v, "resume_files": [drive_ids[k]]} for k, v in apps.items() if k in drive_ids}


@router.get("/")
async def home():
    return RedirectResponse("/candidates")


@router.get("/demo/login")
async def demo_login(user: Annotated[str, Query(pattern=USER_PATTERN)]):
    response = RedirectResponse("/candidates", status_code=303)
    response.set_cookie("demo_user", user, max_age=86400, httponly=True, samesite="lax")
    return response


@router.get("/candidates", response_class=HTMLResponse)
async def candidates(
    request: Request,
    user: CurrentUser,
    service: Service,
):
    dossiers = await service.list_threads(user)
    return TEMPLATES.TemplateResponse(
        request,
        "candidates.html",
        {
            "user": user,
            "dossiers": dossiers,
            "samples": list(_synthetic_applications()),
            "inbox": _inbox_view(service, user),
            "auto_refresh": service.inbox_poller is not None or any(d["status"] == "running" for d in dossiers),
        },
    )


def _inbox_view(service, user: str) -> dict | None:
    """Drive 접수함 상태 (개수·시각·오류 코드만). 접수함 소유자에게만 보여 준다."""
    poller = service.inbox_poller
    if poller is None or poller.owner_id != user:
        return None
    st = poller.status
    checked = st.last_checked_at.astimezone(KST).strftime("%H:%M:%S") if st.last_checked_at else None
    return {
        "checked": checked,
        "interval": int(poller.interval_s),
        "started": st.started,
        "from_resume": st.from_resume,
        "extract_failed": st.extract_failed,
        "waiting": st.waiting_for_form,
        "invalid": st.invalid_form,
        "error": st.last_error,
    }


@router.post("/candidates")
async def start_screening(
    sample: Annotated[str, Form()],
    user: CurrentUser,
    service: Service,
    omit_salary: Annotated[bool, Form()] = False,
):
    samples = _synthetic_applications()
    if sample not in samples:
        raise HTTPException(status_code=400, detail={"code": "UNKNOWN_SAMPLE", "message": "없는 합성 지원자입니다."})
    app = samples[sample]
    thread_id = await service.screen(
        user,
        ScreenCommand(
            candidate_alias=app["candidate_alias"],
            target_role=app["target_role"],
            resume_files=app["resume_files"],
            declared_years_of_exp=app["declared_years_of_exp"],
            desired_salary=None if omit_salary else app["desired_salary"],
            available_in_weeks=app["available_in_weeks"],
        ),
    )
    return RedirectResponse(f"/candidates/{thread_id}", status_code=303)


@router.get("/candidates/{thread_id}", response_class=HTMLResponse)
async def candidate_detail(
    request: Request,
    thread_id: UUID,
    user: CurrentUser,
    service: Service,
):
    dossier = await service.get_dossier(user, str(thread_id))
    return TEMPLATES.TemplateResponse(request, "dossier.html", {"user": user, "d": dossier})


@router.post("/candidates/{thread_id}/approval")
async def candidate_approval(
    thread_id: UUID,
    action: Annotated[str, Form(pattern="^(approve|reject)$")],
    user: CurrentUser,
    service: Service,
    decision: Annotated[str | None, Form()] = None,
    comment: Annotated[str | None, Form(max_length=1000)] = None,
):
    answer: dict = {"action": action}
    if decision in DECISION_LABELS:
        answer["decision"] = decision
    if comment:
        answer["comment"] = comment
    await service.approve(user, str(thread_id), answer)
    return RedirectResponse(f"/candidates/{thread_id}", status_code=303)
