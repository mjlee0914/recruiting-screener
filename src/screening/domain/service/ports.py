"""Port = 도메인이 바깥 세상에 요구하는 기능의 '모양'(Protocol)만 정의한다.

그래프 노드는 이 Protocol에만 의존하고, 실제 Drive/MCP/Notion인지 fake인지는 모른다.
application(유스케이스)은 WorkflowPort에만 의존하고, 심사가 LangGraph로 돈다는 것을 모른다.
어떤 구현을 넣을지는 wiring/screening.py가 USE_FAKES 설정을 보고 정한다.
실패하면 shared.core.exceptions의 PortError 하위 예외를 던진다.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Protocol

from src.screening.domain.enums import SalaryPosition
from src.screening.domain.state import ScreeningContext


# ── 이력서 파일 읽기 (Google Drive MCP) ──
@dataclass(frozen=True)
class ResumeFile:
    file_ref: str  # Drive 파일 ID (데모: data/synthetic 기준 상대 경로)
    content: bytes  # PDF 원본 바이트. doc_verify 노드 안에서만 쓰고 상태에 넣지 않는다


class ResumeSourcePort(Protocol):
    async def fetch(self, file_ref: str) -> ResumeFile: ...

    def view_url(self, file_ref: str) -> str | None:
        """사람이 원본 파일을 열어 볼 주소. 없으면 None.

        파일 내용은 우리 서버를 거치지 않고, 열람 권한은 저장소(Drive)가 확인한다.
        """
        ...


# ── 지원서 정보 추출 (지원서 JSON 없이 이력서 PDF만 올라온 경우) ──
@dataclass(frozen=True)
class ExtractedApplication:
    declared_years_of_exp: float | None  # 이력서 근무 기간으로 계산 (휴직 제외). 기간이 없으면 None
    desired_salary: int | None  # 이력서에 적혀 있을 때만. runtime context로만 넘기고 상태에 넣지 않는다
    available_in_weeks: int | None


class ApplicationExtractorPort(Protocol):
    async def extract(self, file_ref: str) -> ExtractedApplication: ...


# ── 접수함 폴더 감시 (Drive polling) ──
@dataclass(frozen=True)
class InboxFile:
    file_id: str
    title: str  # 파일 이름. 실제 이력서는 이름이 들어 있을 수 있어 가명·로그·화면에 쓰지 않는다
    mime_type: str
    created_at: datetime | None = None  # Drive에 올라온 시각 (모르면 None)


class ResumeInboxPort(Protocol):
    async def list_files(self) -> list[InboxFile]:
        """접수함 폴더의 파일 목록 (이력서 PDF + 같은 이름의 지원서 JSON)."""
        ...

    async def read_application(self, file_id: str) -> dict:
        """지원서 JSON 내용 (D14: 지원서상 경력·희망 연봉·입사 가능 시점)."""
        ...

    async def upload_pdf(self, title: str, content: bytes) -> InboxFile:
        """화면에서 첨부한 PDF를 접수함 폴더에 올린다. 이후 처리는 Drive에 직접 올린 파일과 같다."""
        ...

    async def trash(self, file_id: str) -> None:
        """업로드가 중간에 실패했을 때 이미 올린 파일을 휴지통으로 (이 앱이 만든 파일만)."""
        ...


# ── 연봉 밴드 비교 (Streamable HTTP MCP, D13) ──
@dataclass(frozen=True)
class SalaryComparison:
    band_level: str | None  # L1/L2/L3, 연차가 어느 밴드에도 안 맞으면 None
    position: SalaryPosition  # 금액은 돌려주지 않는다 → 상태·트레이스에 희망 연봉이 남지 않음


class SalaryBandPort(Protocol):
    async def compare(self, years_of_exp: float, desired_salary: int) -> SalaryComparison: ...


# ── 검토 카드 발행 (Notion MCP, D10·D11) ──
@dataclass(frozen=True)
class PublishedCard:
    url: str
    created: bool  # True = 이번에 새로 만듦, False = 같은 멱등 키 페이지가 이미 있어서 재사용


class CardPublisherPort(Protocol):
    async def find_by_key(self, idempotency_key: str) -> str | None:
        """같은 키로 발행한 페이지가 있으면 URL, 없으면 None (발행 전 조회, D11)."""
        ...

    async def publish(self, idempotency_key: str, card: dict) -> PublishedCard: ...


# ── 심사 워크플로 실행 (LangGraph) ──
@dataclass(frozen=True)
class WorkflowSnapshot:
    """심사 한 건의 현재 모습. 어떤 엔진으로 돌렸는지와 상관없는 읽기 전용 값.

    application은 이것만 보고 진행 상태를 판단한다. 엔진의 노드 이름이나 스냅샷 객체는 모른다.
    """

    values: Mapping[str, Any]  # 상태 값 (CandidateScreeningState 키)
    running: bool  # 다음에 실행할 단계가 남아 있음 (승인 대기도 포함)
    awaiting_approval: bool  # 사람 승인(interrupt)에서 멈춰 있음
    step_label: str | None = None  # 다음 단계의 화면용 이름 (예: '서류 검증 중'). 끝났으면 None


class WorkflowPort(Protocol):
    async def start(self, thread_id: str, state: dict, context: ScreeningContext) -> None:
        """심사를 처음부터 끝까지(또는 승인 대기까지) 실행한다."""
        ...

    async def snapshot(self, thread_id: str) -> WorkflowSnapshot: ...

    async def resume_approval(self, thread_id: str, answer: dict) -> None:
        """승인 대기에서 사람의 답으로 이어서 실행한다. 대기 중인지는 호출한 쪽이 먼저 확인한다."""
        ...
