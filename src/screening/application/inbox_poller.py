"""Drive 접수함 감시(polling): 새 이력서 PDF가 올라오면 자동으로 심사를 시작한다.

흐름: 폴더 목록 → 같은 이름의 지원서 JSON이 있는 PDF만 → JSON 검증 → claim(원자적) → service.screen
- 지원서 JSON(D14: 지원서상 경력·희망 연봉·입사 가능 시점)이 아직 없으면 '대기'로 두고 다음 주기에 다시 본다.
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
from src.screening.domain.service.ports import InboxFile, ResumeInboxPort
from src.shared.core.exceptions import PortError

logger = logging.getLogger(__name__)

PDF = "application/pdf"


class ApplicationForm(BaseModel):
    """접수함의 지원서 JSON. API 요청(ApplicationIn)과 같은 범위로 검증한다."""

    candidate_alias: str | None = Field(default=None, pattern=r"^[A-Za-z0-9-]{1,20}$")
    target_role: Literal["backend-engineer"] = "backend-engineer"
    declared_years_of_exp: float = Field(ge=0, le=50)
    desired_salary: int | None = Field(default=None, ge=0, le=100_000)  # 선택 (D14 보완)
    available_in_weeks: int | None = Field(default=None, ge=0, le=52)


def alias_for(file_id: str, form: ApplicationForm) -> str:
    return form.candidate_alias or "D-" + hashlib.sha256(file_id.encode()).hexdigest()[:8]


def _stem(title: str) -> str:
    return title.rsplit(".", 1)[0] if "." in title else title


@dataclass
class InboxStatus:
    last_checked_at: datetime | None = None
    started: int = 0  # 지금까지 자동으로 시작한 심사 수
    waiting_for_form: int = 0  # 마지막 확인 때 지원서 JSON이 없어 대기 중인 PDF 수
    invalid_form: int = 0  # 마지막 확인 때 지원서 JSON 형식이 잘못된 PDF 수
    last_error: str | None = None  # 오류 코드만


@dataclass
class DriveInboxPoller:
    inbox: ResumeInboxPort
    claims: InboxClaimRepository
    service: ScreeningService
    owner_id: str
    interval_s: float = 60.0
    status: InboxStatus = field(default_factory=InboxStatus)

    async def poll_once(self) -> list[str]:
        """한 번 훑고, 이번에 시작한 thread_id 목록을 돌려준다."""
        try:
            files = await self.inbox.list_files()
        except PortError as e:
            self._error(e.code)
            return []

        forms = {_stem(f.title): f for f in files if f.title.lower().endswith(".json")}
        pdfs = [f for f in files if f.mime_type == PDF or f.title.lower().endswith(".pdf")]
        started, waiting, invalid = [], 0, 0
        for pdf in pdfs:
            if await self.claims.is_claimed(pdf.file_id):
                continue
            form_file = forms.get(_stem(pdf.title))
            if form_file is None:
                waiting += 1
                continue
            form = await self._read_form(form_file)
            if form is None:
                invalid += 1
                continue
            if not await self.claims.claim(pdf.file_id, self.owner_id):
                continue  # 다른 poller가 먼저 가져감
            thread_id = await self.service.screen(self.owner_id, self._command(pdf, form))
            await self.claims.attach_thread(pdf.file_id, thread_id)
            started.append(thread_id)

        self.status = InboxStatus(
            last_checked_at=datetime.now(UTC),
            started=self.status.started + len(started),
            waiting_for_form=waiting,
            invalid_form=invalid,
        )
        if started or invalid:
            logger.info("drive inbox: started=%d waiting=%d invalid=%d", len(started), waiting, invalid)
        return started

    async def _read_form(self, form_file: InboxFile) -> ApplicationForm | None:
        try:
            return ApplicationForm.model_validate(await self.inbox.read_application(form_file.file_id))
        except (PortError, ValidationError):
            return None  # 내용은 로그에 남기지 않음 (희망 연봉 등)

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
            last_checked_at=datetime.now(UTC), started=self.status.started, last_error=code
        )
        logger.warning("drive inbox poll failed: %s", code)

    async def run_forever(self) -> None:
        while True:
            try:
                await self.poll_once()
            except Exception as e:  # noqa: BLE001 — 감시 루프는 죽지 않게. 타입 이름만 기록
                self._error(type(e).__name__)
            await asyncio.sleep(self.interval_s)
