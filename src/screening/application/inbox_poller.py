"""Drive 접수함 감시(polling): 새 이력서 PDF가 올라오면 자동으로 심사를 시작한다.

흐름: 폴더 목록 → 새 PDF → claim(원자적) → 지원서 정보 준비 → service.screen
- 지원서 정보: 같은 이름의 지원서 JSON이 있으면 그것을 쓴다 (D14).
  없으면 이력서 PDF에서 추출한다 (D14 보완 2): 근무 기간으로 경력 연수 계산, 희망 연봉·입사 시점은 적혀 있을 때만.
  이 경우 application_source='resume'으로 표시하고 H2(지원서 경력 vs 이력서 기간)는 판단하지 않는다.
- 추출이 실패하면 claim을 풀어 다음 주기에 다시 시도하고, 같은 파일이 MAX_EXTRACT_FAILURES번 실패하면 멈춘다.
- 가명은 파일 이름에서 만들지 않는다 (실제 이력서 파일 이름엔 이름이 들어 있곤 함).
  JSON의 candidate_alias(영문·숫자만) 또는 파일 ID 해시로 만든다.
- 포트폴리오·자기소개서: 파일 이름에서 서류 종류 낱말(이력서·포트폴리오·resume 등)을 빼고 같은 이름이 남으면
  같은 지원자의 서류로 묶는다 (예: 윤재희_이력서.pdf + 윤재희_포트폴리오.pdf, C012.pdf + C012_portfolio.pdf).
  한 지원자의 파일이 나눠 올라와도 함께 읽도록, 묶음의 모든 파일이 settle_s초 동안 그대로일 때 시작한다.
  심사가 시작된 뒤 올라온 추가 서류는 따로 심사하지 않고(claim) 개수만 알린다.
- 화면 업로드(submit_upload): 첨부 파일을 접수함 폴더에 올리고 바로 확인한다. 함께 올린 묶음은 다 올라온 것이
  확실하므로 settle_s를 기다리지 않는다. 이후 처리(묶기·추출·심사 시작)는 Drive에 직접 올린 파일과 같다.
- 로그에는 파일 이름·지원서 내용 대신 개수와 오류 코드만 남긴다.
- 심사 결과는 사람이 승인하기 전까지 'AI 권고'다. polling은 시작만 자동이고 승인은 자동이 아니다.
"""
import asyncio
import contextlib
import hashlib
import logging
import re
import time
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, ValidationError

from src.screening.application.documents import RESUME, document_kind, document_labels
from src.screening.application.service import ScreenCommand, ScreeningService
from src.screening.application.uploads import (
    UploadDocument,
    new_upload_key,
    upload_titles,
)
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
UPLOAD_POLL_DELAYS = (0.0, 2.0, 5.0, 10.0)  # 업로드 직후 Drive 검색에 안 잡히면 조금씩 기다렸다 다시 확인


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


RESUME_WORDS = frozenset({"이력서", "경력기술서", "resume", "cv"})
# 파일 이름에서 '어떤 서류인지·어떤 직무인지·언제 버전인지'를 나타내는 낱말. 이것들을 빼고 남는 부분이 지원자 열쇠다.
NOISE_WORDS = RESUME_WORDS | frozenset({
    "포트폴리오", "portfolio", "자기소개서", "자소서", "cover", "letter", "coverletter", "지원서", "첨부",
    "백엔드", "backend", "개발자", "developer", "engineer", "신입", "경력", "최종", "final",
})
_SPLIT = re.compile(r"[\s_\-.()\[\]]+")
_VERSION = re.compile(r"(19|20)\d{2}(\d{2}){0,2}|v\d+")


def _tokens(stem: str) -> list[str]:
    return [t for t in _SPLIT.split(stem.lower()) if t]


def person_key(title: str) -> str:
    """'윤재희_이력서', '윤재희_포트폴리오', '이력서_윤재희_2026' → '윤재희'. 남는 게 없으면 이름 전체."""
    tokens = _tokens(_stem(title))
    kept = [t for t in tokens if t not in NOISE_WORDS and not _VERSION.fullmatch(t)]
    return "_".join(kept) or "_".join(tokens)


def _main_rank(pdf: InboxFile) -> tuple:
    """묶음의 대표(이력서) 고르기: 이력서 낱말 있음 → 서류 낱말 없음 → 그 밖(포트폴리오 등)."""
    tokens = set(_tokens(_stem(pdf.title)))
    kind = 0 if tokens & RESUME_WORDS else 1 if not tokens & NOISE_WORDS else 2
    return kind, len(pdf.title), pdf.title


def kinds_of(docs: list[InboxFile]) -> list[str]:
    """묶음의 서류 종류: 첫 파일은 이력서, 나머지는 파일 이름의 종류 낱말 (포트폴리오·자기소개서·경력기술서·첨부 서류)."""
    return [RESUME] + [document_kind(d.title) for d in docs[1:]]


def group_documents(pdfs: list[InboxFile]) -> dict[str, list[InboxFile]]:
    """이력서 file_id → [이력서, 추가 서류...]. 서류 종류 낱말(이력서·포트폴리오·자기소개서·resume·CV 등),
    직무·버전 낱말을 빼고 같은 지원자 열쇠가 남는 파일끼리 묶는다.
    예: 윤재희_이력서.pdf + 윤재희_포트폴리오.pdf, C012.pdf + C012_portfolio.pdf, 문가람_경력기술서 + 문가람_자기소개서.
    한계: 같은 폴더에 동명이인이 이름만으로 올리면 한 사람으로 묶인다."""
    by_key: dict[str, list[InboxFile]] = {}
    for pdf in pdfs:
        by_key.setdefault(person_key(pdf.title), []).append(pdf)
    groups: dict[str, list[InboxFile]] = {}
    for docs in by_key.values():
        main = min(docs, key=_main_rank)
        groups[main.file_id] = [main] + sorted((d for d in docs if d is not main), key=lambda d: d.title)
    return groups


@dataclass(frozen=True)
class InboxEntry:
    """접수함의 지원자 한 명(이력서 + 추가 서류 묶음). 파일 이름은 담지 않는다 (실제 이름이 들어 있을 수 있음)."""
    state: str  # started | processing | settling | waiting_form | invalid_form | retrying | extract_failed
    documents: tuple[str, ...]  # ("이력서", "포트폴리오", "자기소개서")
    has_form: bool  # 같은 이름의 지원서 JSON이 있는가
    uploaded_at: datetime  # 묶음에서 가장 먼저 올라온 시각 (Drive 값이 없으면 처음 본 시각)
    thread_id: str | None = None
    late_documents: int = 0  # 심사 시작 뒤 올라와 반영하지 못한 추가 서류 수


@dataclass
class InboxStatus:
    last_checked_at: datetime | None = None
    started: int = 0  # 지금까지 자동으로 시작한 심사 수
    from_resume: int = 0  # 그중 지원서 JSON 없이 이력서에서 추출해 시작한 수
    waiting_for_form: int = 0  # 추출기가 없을 때: 지원서 JSON이 없어 대기 중인 PDF 수
    invalid_form: int = 0  # 마지막 확인 때 지원서 JSON 형식이 잘못된 PDF 수
    extract_failed: int = 0  # 이력서에서 지원서 정보 추출을 MAX번 실패해 멈춘 PDF 수
    settling: int = 0  # 방금 올라와 같은 지원자의 다른 서류를 기다리는 이력서 수
    with_portfolio: int = 0  # 자동 시작한 심사 중 포트폴리오가 함께 있던 수
    late_attachments: int = 0  # 심사 시작 뒤 올라와 반영하지 못한 추가 서류 수
    entries: list["InboxEntry"] = field(default_factory=list)  # 마지막 확인 때 접수함에 있던 지원자별 묶음
    last_error: str | None = None  # 오류 코드만


@dataclass
class DriveInboxPoller:
    inbox: ResumeInboxPort
    claims: InboxClaimRepository
    service: ScreeningService
    owner_id: str
    extractor: ApplicationExtractorPort | None = None  # 없으면 지원서 JSON이 올 때까지 대기
    interval_s: float = 60.0
    settle_s: float = 0.0  # 묶음의 파일이 이 시간 동안 그대로여야 시작 (나눠 올린 포트폴리오 기다리기)
    status: InboxStatus = field(default_factory=InboxStatus)
    _first_seen: dict[str, float] = field(default_factory=dict)  # file_id → 처음 본 시각(monotonic)
    _first_seen_at: dict[str, datetime] = field(default_factory=dict)  # file_id → 처음 본 시각(표시용)
    _failures: dict[str, int] = field(default_factory=dict)  # file_id → 추출 실패 횟수
    _ready: set[str] = field(default_factory=set)  # 화면에서 묶음째 올린 파일: settle_s를 기다리지 않음
    _lock: asyncio.Lock = field(default_factory=asyncio.Lock)  # 주기 확인과 업로드 직후 확인이 겹치지 않게
    _background: set[asyncio.Task] = field(default_factory=set)

    # ── 화면 업로드 ──
    async def submit_upload(self, docs: list[UploadDocument]) -> int:
        """첨부 파일을 접수함에 올리고, 바로 확인을 예약한다. 올린 파일 수를 돌려준다.

        중간에 실패하면 이미 올린 파일은 심사하지 않게 차지(claim)하고 휴지통으로 보낸 뒤 오류를 그대로 올린다.
        (반쪽 묶음이 나중에 따로 심사되면 안 된다)
        """
        titles = upload_titles(docs, new_upload_key())
        uploaded: list[str] = []
        try:
            for doc, title in zip(docs, titles, strict=True):
                uploaded.append((await self.inbox.upload_pdf(title, doc.content)).file_id)
        except PortError:
            for file_id in uploaded:
                await self.claims.claim(file_id, self.owner_id)
                with contextlib.suppress(PortError):
                    await self.inbox.trash(file_id)
            logger.warning("inbox upload failed after %d/%d files", len(uploaded), len(docs))
            raise
        self._ready.update(uploaded)
        task = asyncio.create_task(self._poll_until_seen(set(uploaded)))
        self._background.add(task)
        task.add_done_callback(self._background.discard)
        logger.info("inbox upload: files=%d", len(uploaded))
        return len(uploaded)

    async def _poll_until_seen(self, file_ids: set[str]) -> None:
        for delay in UPLOAD_POLL_DELAYS:
            await asyncio.sleep(delay)
            try:
                await self.poll_once()
            except Exception as e:  # noqa: BLE001 — 실패해도 주기 확인이 이어서 처리한다
                self._error(type(e).__name__)
            if file_ids <= self._first_seen.keys():
                return

    async def aclose(self) -> None:
        for task in list(self._background):
            task.cancel()
        await asyncio.gather(*self._background, return_exceptions=True)

    async def poll_once(self) -> list[str]:
        """한 번 훑고, 이번에 시작한 thread_id 목록을 돌려준다."""
        async with self._lock:
            return await self._poll()

    async def _poll(self) -> list[str]:
        try:
            files = await self.inbox.list_files()
        except PortError as e:
            self._error(e.code)
            return []

        forms = {_stem(f.title): f for f in files if f.title.lower().endswith(".json")}
        pdfs = [f for f in files if f.mime_type == PDF or f.title.lower().endswith(".pdf")]
        now, wall = time.monotonic(), datetime.now(UTC)
        for f in pdfs:
            self._first_seen.setdefault(f.file_id, now)
            self._first_seen_at.setdefault(f.file_id, wall)
        started, from_resume, with_portfolio, waiting, invalid, settling, late = [], 0, 0, 0, 0, 0, 0
        entries: list[InboxEntry] = []
        for main_id, docs in group_documents(pdfs).items():
            pdf, attachments = docs[0], docs[1:]
            form_file = forms.get(_stem(pdf.title))

            def record(state: str, thread_id: str | None = None, late_documents: int = 0,
                       docs: list[InboxFile] = docs, form_file: InboxFile | None = form_file) -> None:
                entries.append(InboxEntry(
                    state=state,
                    documents=tuple(document_labels([d.file_id for d in docs], kinds_of(docs))),
                    has_form=form_file is not None,
                    uploaded_at=min(d.created_at or self._first_seen_at[d.file_id] for d in docs),
                    thread_id=thread_id,
                    late_documents=late_documents,
                ))

            if await self.claims.is_claimed(main_id):
                # 이미 심사한 지원자: 나중에 올라온 추가 서류는 따로 심사하지 않게 차지만 한다
                for extra in attachments:
                    if not await self.claims.is_claimed(extra.file_id) and await self.claims.claim(extra.file_id, self.owner_id):
                        late += 1
                late_docs = sum([await self.claims.thread_for(a.file_id) is None for a in attachments])
                thread_id = await self.claims.thread_for(main_id)
                record("started" if thread_id else "processing", thread_id, late_docs)
                continue
            if any(now - self._first_seen[d.file_id] < self.settle_s and d.file_id not in self._ready for d in docs):
                settling += 1  # 같은 지원자의 서류가 더 올라올 수 있어 잠시 기다린다
                record("settling")
                continue
            if form_file is None and self.extractor is None:
                waiting += 1
                record("waiting_form")
                continue
            if form_file is None and self._failures.get(pdf.file_id, 0) >= MAX_EXTRACT_FAILURES:
                record("extract_failed")
                continue
            form = None
            if form_file is not None:
                form = await self._read_form(form_file)
                if form is None:
                    invalid += 1
                    record("invalid_form")
                    continue
            # 비싼 추출(LLM)을 두 poller가 같이 하지 않도록 먼저 차지한다
            if not await self.claims.claim(pdf.file_id, self.owner_id):
                record("processing")
                continue
            cmd = self._command(pdf, form) if form else await self._extract(pdf)
            if cmd is None:
                await self.claims.release(pdf.file_id)  # 다음 주기에 다시 시도
                failed_out = self._failures.get(pdf.file_id, 0) >= MAX_EXTRACT_FAILURES
                record("extract_failed" if failed_out else "retrying")
                continue
            cmd = replace(cmd, resume_files=[d.file_id for d in docs], document_kinds=kinds_of(docs))
            thread_id = await self.service.screen(self.owner_id, cmd)
            await self.claims.attach_thread(pdf.file_id, thread_id)
            for extra in attachments:  # 추가 서류도 이 심사에 쓰였으니 따로 심사하지 않게
                if await self.claims.claim(extra.file_id, self.owner_id):
                    await self.claims.attach_thread(extra.file_id, thread_id)
            started.append(thread_id)
            from_resume += form is None
            with_portfolio += bool(attachments)
            record("started", thread_id)

        entries.sort(key=lambda e: e.uploaded_at, reverse=True)
        self.status = InboxStatus(
            last_checked_at=datetime.now(UTC),
            started=self.status.started + len(started),
            from_resume=self.status.from_resume + from_resume,
            waiting_for_form=waiting,
            invalid_form=invalid,
            extract_failed=sum(n >= MAX_EXTRACT_FAILURES for n in self._failures.values()),
            settling=settling,
            with_portfolio=self.status.with_portfolio + with_portfolio,
            late_attachments=self.status.late_attachments + late,
            entries=entries,
        )
        if started or invalid or late:
            logger.info(
                "drive inbox: started=%d with_portfolio=%d from_resume=%d waiting=%d invalid=%d late_attachments=%d",
                len(started), with_portfolio, from_resume, waiting, invalid, late,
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
            with_portfolio=self.status.with_portfolio,
            late_attachments=self.status.late_attachments,
            entries=self.status.entries,  # 확인 실패 때는 마지막으로 본 목록을 유지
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
