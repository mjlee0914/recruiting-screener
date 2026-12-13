"""Port = 도메인이 바깥 세상에 요구하는 기능의 '모양'(Protocol)만 정의한다.

그래프 노드는 이 Protocol에만 의존하고, 실제 Drive/MCP/Notion인지 fake인지는 모른다.
어떤 구현을 넣을지는 wiring/screening.py가 USE_FAKES 설정을 보고 정한다.
실패하면 shared.core.exceptions의 PortError 하위 예외를 던진다.
"""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from src.screening.domain.enums import SalaryPosition


# ── 이력서 파일 읽기 (Google Drive MCP) ──
@dataclass(frozen=True)
class ResumeFile:
    file_ref: str  # Drive 파일 ID (데모: data/synthetic 기준 상대 경로)
    content: bytes  # PDF 원본 바이트. doc_verify 노드 안에서만 쓰고 상태에 넣지 않는다


class ResumeSourcePort(Protocol):
    async def fetch(self, file_ref: str) -> ResumeFile: ...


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
