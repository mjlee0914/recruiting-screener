"""Jinja2 화면. 데이터는 JSON API와 같은 service(dossier)에서 가져온다 → 화면 숫자는 모두 상태에서 계산.

데모 로그인: /demo/login?user=alice → demo_user 쿠키. (실제 인증 아님)
"""
import json
import re
from datetime import datetime, timedelta, timezone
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
from src.screening.presentation.glossary import glossary, term
from src.screening.presentation.jobs import (
    FLAGS,
    JOBS,
    JOBS_BY_ID,
    STAGE_STATUSES,
    STAGES,
    filter_dossiers,
    stage_counts,
)
from src.screening.presentation.pseudonyms import assign_names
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
DRIVE_ID = re.compile(r"\b[A-Za-z0-9_-]{25,}\b")


def evidence_location(location: str | None) -> str:
    """근거 위치의 Drive 파일 ID(내부 식별자)를 화면에서는 '이력서'로 보여 준다."""
    return DRIVE_ID.sub("이력서", location or "")


def kst_datetime(value: datetime | None) -> str:
    """접수 시각을 한국 시간 'YYYY.MM.DD HH:MM'으로."""
    return value.astimezone(KST).strftime("%Y.%m.%d %H:%M") if value else "—"


def _with_names(dossiers: list[dict], names: dict[str, str] | None = None) -> list[dict]:
    """화면 표시용 한국어 가명을 붙인다 (상태에는 저장하지 않음). names가 없으면 목록의 접수 순서로 배정."""
    if names is None:
        ordered = sorted(dossiers, key=lambda d: d["applied_at"])
        names = assign_names(d["candidate_alias"] for d in ordered)
    for d in dossiers:
        d["display_name"] = names.get(d["candidate_alias"], d["candidate_alias"])
    return dossiers


TEMPLATES.env.filters["loc"] = evidence_location
TEMPLATES.env.filters["kst"] = kst_datetime
TEMPLATES.env.globals.update(
    term=term,
    glossary=glossary,
    decision_labels=DECISION_LABELS,
    status_labels=STATUS_LABELS,
    salary_labels=SALARY_LABELS,
    source_labels=SOURCE_LABELS,
    jobs_by_id=JOBS_BY_ID,
)


def _synthetic_applications() -> dict[str, dict]:
    """합성 지원서 목록. RESUME_SOURCE=drive면 Drive에 올린 지원자만, 파일 참조는 Drive 파일 ID로."""
    settings = get_settings()
    folder = settings.data_dir / "applications"
    apps = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in sorted(folder.glob("*.json"))}
    if settings.resume_source != "drive":
        return apps
    drive_ids = json.loads(settings.drive_files_path.read_text()) if settings.drive_files_path.is_file() else {}
    out = {}
    for k, v in apps.items():  # 이력서·포트폴리오가 모두 Drive에 있는 지원자만 (파일 이름 = 키)
        stems = [Path(f).stem for f in v["resume_files"]]
        if all(stem in drive_ids for stem in stems):
            out[k] = {**v, "resume_files": [drive_ids[stem] for stem in stems]}
    return out


@router.get("/", response_class=HTMLResponse)
async def home(request: Request, user: CurrentUser, service: Service):
    """홈: 확인할 일(승인 대기·오류)과 공고별 현황."""
    dossiers = _with_names(await service.list_threads(user))
    return TEMPLATES.TemplateResponse(
        request,
        "home.html",
        {
            "user": user,
            "active": "home",
            "jobs": _job_rows(dossiers),
            "awaiting": [d for d in dossiers if d["status"] == "awaiting_approval"],
            "running": sum(d["status"] == "running" for d in dossiers),
            "attention": [d for d in dossiers if d["status"] in ("failed", "approved")],
            "inbox": _inbox_view(service, user),
        },
    )


@router.get("/jobs", response_class=HTMLResponse)
async def job_list(request: Request, user: CurrentUser, service: Service):
    dossiers = _with_names(await service.list_threads(user))
    return TEMPLATES.TemplateResponse(
        request, "jobs.html", {"user": user, "active": "jobs", "jobs": _job_rows(dossiers)}
    )


def _job_rows(dossiers: list[dict]) -> list[dict]:
    return [
        {
            "job": job,
            "total": sum(d["target_role"] == job.job_id for d in dossiers),
            "awaiting": sum(d["target_role"] == job.job_id and d["status"] == "awaiting_approval" for d in dossiers),
        }
        for job in JOBS
    ]


@router.get("/jobs/{job_id}", response_class=HTMLResponse)
async def job_detail(
    request: Request,
    job_id: str,
    user: CurrentUser,
    service: Service,
    stage: str = "all",
    decision: str = "",
    flag: str = "",
    q: Annotated[str, Query(max_length=40)] = "",
    view: str = "candidates",
):
    job = JOBS_BY_ID.get(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "JOB_NOT_FOUND", "message": "없는 공고입니다."})
    everyone = _with_names(await service.list_threads(user))
    in_job = [d for d in everyone if d["target_role"] == job_id]
    shown = filter_dossiers(in_job, stage=stage, decision=decision, flag=flag, q=q)
    return TEMPLATES.TemplateResponse(
        request,
        "job.html",
        {
            "user": user,
            "active": "jobs",
            "job": job,
            "dossiers": shown,
            "total": len(in_job),
            "counts": stage_counts(in_job),
            "stages": STAGES,
            "flags": FLAGS,
            "filters": {
                "stage": stage if stage in STAGE_STATUSES else "all",
                "decision": decision if decision in DECISION_LABELS else "",
                "flag": flag if flag in FLAGS else "",
                "q": q,
            },
            "samples": list(_synthetic_applications()) if job.ready else [],
            "inbox": _inbox_view(service, user, everyone) if job.ready else None,
            "view": "inbox" if view == "inbox" else "candidates",
            "auto_refresh": job.ready and (service.inbox_poller is not None or any(d["status"] == "running" for d in in_job)),
        },
    )


@router.get("/demo/login")
async def demo_login(user: Annotated[str, Query(pattern=USER_PATTERN)]):
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("demo_user", user, max_age=86400, httponly=True, samesite="lax")
    return response


@router.get("/candidates")
async def candidates(request: Request):
    """예전 주소: 백엔드 개발자 공고의 지원자 목록으로 보낸다 (필터 쿼리 유지)."""
    query = f"?{request.url.query}" if request.url.query else ""
    return RedirectResponse(f"/jobs/backend-engineer{query}")


INBOX_STATE_LABELS = {
    "started": "심사 시작",
    "processing": "처리 중",
    "settling": "곧 시작 — 같은 지원자의 다른 서류를 잠시 기다리는 중",
    "waiting_form": "지원서 JSON을 기다리는 중",
    "invalid_form": "지원서 JSON 형식 오류 — declared_years_of_exp 등 필드를 확인하세요",
    "retrying": "지원서 정보 추출 실패 — 다음 확인 때 다시 시도",
    "extract_failed": "이력서에서 지원서 정보를 읽지 못함 — 같은 이름의 .json을 올려 주세요",
}


def _inbox_view(service, user: str, dossiers: list[dict] | None = None) -> dict | None:
    """Drive 접수함 상태. 파일 이름은 보여 주지 않는다 (실제 이력서 파일 이름엔 이름이 들어 있곤 함).
    지원자별 묶음은 가명·서류 종류·올라온 시각·상태로 보여 주고, 실제 파일은 Drive 폴더 링크로 연다.
    접수함 소유자에게만 보여 준다."""
    poller = service.inbox_poller
    if poller is None or poller.owner_id != user:
        return None
    st = poller.status
    checked = st.last_checked_at.astimezone(KST).strftime("%H:%M:%S") if st.last_checked_at else None
    by_thread = {d["thread_id"]: d for d in dossiers or []}
    folder_id = get_settings().drive_inbox_folder_id
    return {
        "rows": [
            {
                "entry": e,
                "dossier": by_thread.get(e.thread_id),
                "label": INBOX_STATE_LABELS.get(e.state, e.state),
            }
            for e in st.entries
        ],
        "folder_url": f"https://drive.google.com/drive/folders/{folder_id}" if folder_id else None,
        "checked": checked,
        "interval": int(poller.interval_s),
        "started": st.started,
        "from_resume": st.from_resume,
        "extract_failed": st.extract_failed,
        "settling": st.settling,
        "with_portfolio": st.with_portfolio,
        "late": st.late_attachments,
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
    _with_names([dossier], assign_names(await service.alias_order(user)))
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
