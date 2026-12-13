"""LLM 구조화 출력 모양(Pydantic) + LLM 역할 Port.

실제 LLM은 with_structured_output(이 모델)로 이 모양만 돌려주게 하고,
fake LLM은 테스트 시나리오대로 이 모양을 만들어 돌려준다. 노드는 둘을 구분하지 않는다.
"""
from typing import Literal, Protocol

from pydantic import BaseModel, Field

Verdict = Literal["PASS", "CONDITIONAL", "HOLD", "REJECT"]
ReviewerRole = Literal["tech", "hr"]


# ── doc_verify: 이력서에서 뽑은 사실 ──
class Fact(BaseModel):
    claim: str  # 예: "FastAPI로 주문 API 운영"
    evidence_quote: str  # 이력서의 짧은 인용 (근거 없는 사실은 만들지 않는다)
    location: str  # 예: "C001.pdf p.1"


class ResumeFactsOut(BaseModel):
    facts: list[Fact] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)  # 문서에서 확인할 수 없는 루브릭 항목 (예: R3)


# ── 지원서 정보 추출: 이력서에서 기간·처우 조건만 ──
class Period(BaseModel):
    start: str = Field(description="YYYY.MM")
    end: str | None = Field(default=None, description="YYYY.MM, 재직 중이면 null")


class ApplicationExtractOut(BaseModel):
    employments: list[Period] = Field(default_factory=list)  # 회사 근무 기간 (학업·교육 과정 제외)
    leaves: list[Period] = Field(default_factory=list)  # 휴직·군 복무 등 명시된 기간 (사유는 받지 않음)
    desired_salary: int | None = None  # 만원 단위, 이력서에 명시된 경우만
    available_in_weeks: int | None = None  # 이력서에 명시된 경우만


# ── tech_review / hr_review / peer_critique ──
class ReviewIssue(BaseModel):
    issue_code: str  # 루브릭 ID(R3, H3) 또는 IssueCode 값
    summary: str  # 희망 연봉 금액·이름을 쓰지 않는다
    evidence_quote: str | None = None
    location: str | None = None
    resolved: bool = False


class ReviewOut(BaseModel):
    verdict: Verdict
    summary: str
    issues: list[ReviewIssue] = Field(default_factory=list)


# ── build_card: 면접 질문 ──
class InterviewQuestion(BaseModel):
    question: str
    targets_issue: str  # 이 질문으로 확인하려는 쟁점 코드


class InterviewQuestionsOut(BaseModel):
    questions: list[InterviewQuestion] = Field(min_length=3, max_length=3)


class ScreeningLLMPort(Protocol):
    """심사 그래프가 LLM에게 시키는 일 5가지. 입력에는 가명·사실·코드만 넣는다."""

    async def extract_facts(self, documents: list[dict]) -> ResumeFactsOut: ...

    async def extract_application(self, documents: list[dict]) -> ApplicationExtractOut: ...

    async def review(self, role: ReviewerRole, payload: dict) -> ReviewOut: ...

    async def critique(self, role: ReviewerRole, own: ReviewOut, other: ReviewOut) -> ReviewOut: ...

    async def supervisor_feedback(self, open_issues: list[dict]) -> str: ...

    async def interview_questions(self, open_issues: list[dict]) -> InterviewQuestionsOut: ...
