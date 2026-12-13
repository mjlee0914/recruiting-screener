"""Drive 접수함 감시(polling): 새 이력서 PDF가 올라오면 자동으로 심사를 시작한다.

흐름: 폴더 목록 → 새 PDF → claim(원자적) → 지원서 정보 준비 → service.screen
- 지원서 정보: 같은 이름의 지원서 JSON이 있으면 그것을 쓴다 (D14).
  없으면 이력서 PDF에서 추출한다 (D14 보완 2): 근무 기간으로 경력 연수 계산, 희망 연봉·입사 시점은 적혀 있을 때만.
  이 경우 application_source='resume'으로 표시하고 H2(지원서 경력 vs 이력서 기간)는 판단하지 않는다.
- 추출이 실패하면 claim을 풀어 다음 주기에 다시 시도하고, 같은 파일이 MAX_EXTRACT_FAILURES번 실패하면 멈춘다.
- 가명은 파일 이름에서 만들지 않는다 (실제 이력서 파일 이름엔 이름이 들어 있곤 함).
  JSON의 candidate_alias(영문·숫자만) 또는 파일 ID 해시로 만든다.
- 로그에는 파일 이름·지원서 내용 대신 개수와 오류 코드만 남긴다.
- 심사 결과는 사람이 승인하기 전까지 'AI 권고'다. polling은 시작만 자동이고 승인은 자동이 아니다.
"""
import asyncio
import hashlib
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from src.screening.application.service import ScreenCommand, ScreeningService
from src.screening.domain.repository.inbox_claim_repository import InboxClaimRepository
from src.screening.domain.service.ports import (
    ApplicationExtractorPort,
    InboxFile,
    ResumeInboxPort,
)
from src.shared.core.exceptions import PortError

logger = logging.getLogger(__name__)

PDF = "application/pdf"
MAX_EXTRACT_FAILURES = 3


class ApplicationForm(BaseModel):
    """접수함의 지원서 JSON. API 요청(ApplicationIn)과 같은 범위로 검증한다."""

    candidate_alias: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,20}$")
    target_role: Literal["backend-engineer"] = "backend-engineer"
    declared_years_of_exp: float = Field(ge=0, le=50)
    desired_salary: int | None = Field(default=None, ge=0, le=100_000)  # 선택 (D14 보완)
    available_in_weeks: int | None = Field(default=None, ge=0, le=52)


def alias_for(file_id: str, form: ApplicationForm | None) -> str:
    if form and form.candidate_alias:
        return form.candidate_alias
    return "D-" + hashlib.sha256(file_id.encode()).hexdigest()[:8]


def _stem(title: str) -> str:
    return title.rsplit(".", 1)[0] if "." in title else title


@dataclass
class InboxStatus:
    last_checked_at: datetime | None = None
    started: int = 0  # 지금까지 자동으로 시작한 심사 수
    from_resume: int = 0  # 그중 지원서 JSON 없이 이력서에서 추출해 시작한 수
    waiting_for_form: int = 0  # 추출기가 없을 때: 지원서 JSON이 없어 대기 중인 PDF 수
    invalid_form: int = 0  # 마지막 확인 때 지원서 JSON 형식이 잘못된 PDF 수
    extract_failed: int = 0  # 이력서에서 지원서 정보 추출을 MAX번 실패해 멈춘 PDF 수
    last_error: str | None = None  # 오류 코드만


@dataclass
class DriveInboxPoller:
    inbox: ResumeInboxPort
    claims: InboxClaimRepository
    service: ScreeningService
    owner_id: str
    extractor: ApplicationExtractorPort | None = None  # 없으면 지원서 JSON이 올 때까지 대기
    interval_s: float = 60.0
    status: InboxStatus = field(default_factory=InboxStatus)
    _failures: dict[str, int] = field(default_factory=dict)  # file_id → 추출 실패 횟수

    async def poll_once(self) -> list[str]:
        """한 번 훑고, 이번에 시작한 thread_id 목록을 돌려준다."""
        try:
            files = await self.inbox.list_files()
        except PortError as e:
            self._error(e.code)
            return []

        forms = {_stem(f.title): f for f in files if f.title.lower().endswith(".json")}
        pdfs = [f for f in files if f.mime_type == PDF or f.title.lower().endswith(".pdf")]
        started, from_resume, waiting, invalid = [], 0, 0, 0
        for pdf in pdfs:
            if await self.claims.is_claimed(pdf.file_id):
                continue
            form_file = forms.get(_stem(pdf.title))
            if form_file is None and self.extractor is None:
                waiting += 1
                continue
            if form_file is None and self._failures.get(pdf.file_id, 0) >= MAX_EXTRACT_FAILURES:
                continue
            form = None
            if form_file is not None:
                form = await self._read_form(form_file)
                if form is None:
                    invalid += 1
                    continue
            # 비싼 추출(LLM)을 두 poller가 같이 하지 않도록 먼저 차지한다
            if not await self.claims.claim(pdf.file_id, self.owner_id):
                continue
            cmd = self._command(pdf, form) if form else await self._extract(pdf)
            if cmd is None:
                await self.claims.release(pdf.file_id)  # 다음 주기에 다시 시도
                continue
            thread_id = await self.service.screen(self.owner_id, cmd)
            await self.claims.attach_thread(pdf.file_id, thread_id)
            started.append(thread_id)
            from_resume += form is None

        self.status = InboxStatus(
            last_checked_at=datetime.now(UTC),
            started=self.status.started + len(started),
            from_resume=self.status.from_resume + from_resume,
            waiting_for_form=waiting,
            invalid_form=invalid,
            extract_failed=sum(n >= MAX_EXTRACT_FAILURES for n in self._failures.values()),
        )
        if started or invalid:
            logger.info(
                "drive inbox: started=%d from_resume=%d waiting=%d invalid=%d",
                len(started), from_resume, waiting, invalid,
            )
        return started

    async def _read_form(self, form_file: InboxFile) -> ApplicationForm | None:
        try:
            return ApplicationForm.model_validate(await self.inbox.read_application(form_file.file_id))
        except (PortError, ValidationError):
            return None  # 내용은 로그에 남기지 않음 (희망 연봉 등)

    async def _extract(self, pdf: InboxFile) -> ScreenCommand | None:
        """지원서 JSON이 없을 때 이력서에서 지원서 항목을 추출한다. 실패하면 None (내용은 로그에 안 남김)."""
        try:
            app = await self.extractor.extract(pdf.file_id)
        except Exception as e:  # noqa: BLE001 — Drive·LLM 오류 모두 다음 주기에 재시도
            self._failures[pdf.file_id] = self._failures.get(pdf.file_id, 0) + 1
            logger.warning(
                "application extract failed: %s (%d/%d)",
                type(e).__name__, self._failures[pdf.file_id], MAX_EXTRACT_FAILURES,
            )
            return None
        self._failures.pop(pdf.file_id, None)
        return ScreenCommand(
            candidate_alias=alias_for(pdf.file_id, None),
            target_role="backend-engineer",
            resume_files=[pdf.file_id],
            declared_years_of_exp=app.declared_years_of_exp,
            desired_salary=app.desired_salary,
            available_in_weeks=app.available_in_weeks,
            application_source="resume",
        )

    @staticmethod
    def _command(pdf: InboxFile, form: ApplicationForm) -> ScreenCommand:
        return ScreenCommand(
            candidate_alias=alias_for(pdf.file_id, form),
            target_role=form.target_role,
            resume_files=[pdf.file_id],
            declared_years_of_exp=form.declared_years_of_exp,
            desired_salary=form.desired_salary,
            available_in_weeks=form.available_in_weeks,
        )

    def _error(self, code: str) -> None:
        self.status = InboxStatus(
            last_checked_at=datetime.now(UTC),
            started=self.status.started,
            from_resume=self.status.from_resume,
            last_error=code,
        )
        logger.warning("drive inbox poll failed: %s", code)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.poll_once()
            except Exception as e:  # noqa: BLE001 — 감시 루프는 죽지 않게. 타입 이름만 기록
                self._error(type(e).__name__)
            await asyncio.sleep(self.interval_s)
