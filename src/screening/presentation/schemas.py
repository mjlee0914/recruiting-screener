"""API 요청·응답 Pydantic 스키마. 오류 응답에 내부 예외·이력서 내용을 넣지 않는다."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from src.screening.domain.enums import FinalDecision


class ApplicationMeta(BaseModel):
    """지원서 메타 (D14). 희망 연봉은 선택: 안 적으면 null."""

    declared_years_of_exp: float = Field(ge=0, le=50)
    desired_salary: int | None = Field(default=None, ge=0, le=100_000, description="만원/년")
    available_in_weeks: int | None = Field(default=None, ge=0, le=52)


class ScreenRequest(BaseModel):
    candidate_alias: str = Field(pattern=r"^[A-Za-z0-9-]{2,20}$", description="가명 (실명 금지)")
    target_role: Literal["backend-engineer"] = "backend-engineer"
    resume_files: list[str] = Field(min_length=1, max_length=5, description="Drive 파일 참조")
    application: ApplicationMeta


class ScreenResponse(BaseModel):
    thread_id: str
    status: str = "running"


class InterviewQuestionIn(BaseModel):
    question: str = Field(min_length=5, max_length=500)
    targets_issue: str = Field(max_length=40)


class ApprovalRequest(BaseModel):
    action: Literal["approve", "reject"]
    decision: FinalDecision | None = None  # 사람이 바꾼 최종 결정 (승인 시)
    interview_questions: list[InterviewQuestionIn] | None = Field(default=None, min_length=3, max_length=3)
    comment: str | None = Field(default=None, max_length=1000)


class ConflictOut(BaseModel):
    attempt: int
    source: str
    issue_code: str
    summary: str
    evidence_quote: str | None = None
    location: str | None = None
    resolved: bool
    preferred: bool = False  # 우대 사항 쟁점 (미해결 쟁점 수에 넣지 않음)


class DossierResponse(BaseModel):
    thread_id: str
    candidate_alias: str | None
    target_role: str | None
    applied_at: datetime | None = None  # 접수 시각 (서버 기록)
    years_of_exp: float | None = None
    available_in_weeks: int | None = None
    application_source: Literal["form", "resume"] = "form"  # resume = 지원서 없이 이력서에서 추출
    status: Literal["running", "awaiting_approval", "approved", "published", "rejected", "failed"]
    current_step: str | None
    ai_recommendation: FinalDecision | None
    approved_decision: FinalDecision | None
    is_consensus: bool | None
    reconciliation_attempts: int
    salary_position: str | None
    salary_band_level: str | None
    tech_review: dict | None
    hr_review: dict | None
    documents: list[str] = []  # 제출 서류: ["이력서", "포트폴리오", "자기소개서"]
    facts: list[dict]
    portfolio_fact_count: int = 0  # 이력서가 아닌 추가 서류에서 찾은 근거 수
    document_fact_counts: list[int] = []  # documents와 같은 순서의 서류별 근거 수
    document_links: list[str | None] = []  # documents와 같은 순서의 원본 열람 주소 (Drive 미리보기). 없으면 None
    missing: list[str]
    injection_flag_count: int
    conflicts: list[ConflictOut]
    open_issues: list[ConflictOut]  # 핵심 쟁점만 (필수·HR·시스템)
    open_preferred: list[ConflictOut] = []  # 확인되지 않은 우대 사항
    interview_questions: list[dict]
    notion_url: str | None
    errors: list[dict]
    failed_reason: str | None


class ErrorResponse(BaseModel):
    code: str
    message: str
