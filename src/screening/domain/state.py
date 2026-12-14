from dataclasses import dataclass
from typing import Annotated, NotRequired, TypedDict

from src.screening.domain.enums import ConflictSource, FinalDecision


class ConflictReason(TypedDict):
    """쟁점 하나를 담는 양식. 쟁점 ex) 희망 연봉이 밴드를 넘는다."""
    # 중복 판별 칸
    attempt: int # 몇 번째 조정 라운드에서 나왔는지, 0 = 첫 독립 검토
    source: ConflictSource
    issue_code: str # 어떤 쟁점인지

    # 사람이 읽는 내용 칸
    summary: str # 희망 연봉 금액을 적지 않는다.
    evidence_quote: str | None # 근거가 되는 이력서 짧은 인용(1-2 문장)
    location: str | None # 인용 위치 ex) p.1, 경력 2번째 항목

    # 상태 칸
    resolved: bool # 해결여부. 미합의로 끝났을 때 미해결 쟁점을 고를 때 씀
    preferred: NotRequired[bool] # 루브릭의 우대 사항 쟁점인지. 없으면 False (이 칸이 생기기 전 스레드)


def merge_conflicts_dedup(
        original_list: list[ConflictReason],
        new_list: list[ConflictReason]
) -> list[ConflictReason]:
    merged = original_list + new_list
    by_key = {}

    for r in merged:
        the_conflict_key = (r['attempt'], r['source'], r['issue_code'])
        by_key[the_conflict_key] = r
    return list(by_key.values())


def merge_errors_dedup(original_list: list[dict], new_list: list[dict]) -> list[dict]:
    """노드 실패 기록 누적. 병렬 노드(tech_review ∥ hr_review)가 같은 단계에 함께 써도 되고,
    재개·재실행으로 같은 기록이 다시 와도 한 번만 남는다."""
    merged: dict[tuple, dict] = {}
    for e in original_list + new_list:
        merged.setdefault(tuple(sorted(e.items())), e)
    return list(merged.values())

# class HiringAgentState(TypedDict):
#     input: str
#     plan: list[str]
#     past_steps: Annotated[list[tuple[str, str]], operator.add]
#     response_message: str
#     suggested_prompts: list[str]
#     context: HiringContext


class CandidateScreeningState(TypedDict):
    """evaluate skill(과제 심사 그래프)의 상태. 이 dict는 체크포인트(Postgres)에 그대로 저장된다.

    이력서 원문·지원자 이름·연락처·희망 연봉은 넣지 않는다 (D7, D14).
    원문은 doc_verify 노드 안에서만 쓰고, 여기에는 추출된 사실과 가명만 남긴다.
    """

    # 입력 (API: POST /v1/candidate/screen) ──
    candidate_ref: str  # Drive 파일 참조(ID). 원문이 아니라 위치만 저장
    resume_files: list[str]  # 읽을 파일 참조 목록 (이력서 + 포트폴리오 등, C012)
    document_kinds: list[str]  # resume_files와 같은 순서의 서류 종류 ('이력서', '포트폴리오', '자기소개서'...). 파일 이름은 넣지 않음
    candidate_alias: str  # 화면·트레이스용 가명 (예: C-007). 실명 대신 사용
    target_role: str  # 지원 직무 (예: backend-engineer). 루브릭·프롬프트 선택 기준
    years_of_exp: float | None  # 총 경력 연수. 지원서 값, 지원서가 없으면 이력서 기간으로 계산한 값 (계산 불가면 None)
    application_source: str  # 'form'(지원서 제출) | 'resume'(지원서 없음 → 이력서에서 추출, D14 보완 2)
    available_in_weeks: int | None  # 입사 가능 시점(주). H3 확인용. 희망 연봉은 상태가 아니라 ScreeningContext로

    # 서류 검증 (doc_verify) ──
    resume_facts: dict  # {facts:[{claim, evidence_quote, location}], missing:[...], injection_flags:[...]}

    # 처우 확인 (salary_check: 연봉 밴드 MCP 직접 호출, D13) ──
    salary_check: dict  # {band_level, position: SalaryPosition 값}. 희망 연봉 금액은 넣지 않음

    # 교차 검토 (tech_review ∥ hr_review → peer_critique) ──
    tech_review: dict  # 실무 리드 독립 검토 결과. HR 결과를 보지 않고 작성 (D6)
    hr_review: dict  # HR 독립 검토 결과. 실무 리드 결과를 보지 않고 작성 (D6)
    peer_critique: dict  # {tech: 수정된 검토, hr: 수정된 검토}. 서로의 쟁점을 본 뒤의 결과
    conflict_reasons: Annotated[list[ConflictReason], merge_conflicts_dedup]  # 쟁점 누적. 키: (attempt, source, issue_code) (D12)

    # 합의 (reconcile) ──
    is_consensus: bool  # 두 검토가 합의했는지. supervisor가 다음 경로를 고르는 기준
    reconciliation_attempts: int  # 재검토 지시 횟수(supervisor가 올림). 2회 후에도 미합의면 build_card로 종료 (D5)
    review_feedback: str | None  # supervisor가 쓴 재검토 지시문. 첫 검토 땐 None

    # 검토 카드 (build_card) ──
    final_decision: FinalDecision | None  # AI 권고. 사람 승인 전까지 확정 아님 (D16). 심사 전엔 None
    interview_questions: list[dict]  # 면접 질문 3개: {question, targets_issue}. 쟁점과 연결

    # 사람 승인 (approval: interrupt만 하는 노드, D9·D16) ──
    approval: dict | None  # {action: approve|reject, decision, comment}. 승인 전엔 없음

    # 발행 (publish_notion: 승인 노드와 분리, D10) ──
    notion_url: str | None  # 발행된 Notion 페이지 주소. 승인·발행 전엔 None

    # 공통
    errors: Annotated[list[dict], merge_errors_dedup]  # 노드 실패 기록 (Drive·MCP 오류 등). 내부 예외 원문·이력서 내용은 넣지 않음


@dataclass(frozen=True)
class ScreeningContext:
    """실행할 때만 넘기고 체크포인트에는 저장되지 않는 값 (LangGraph runtime context).

    희망 연봉은 salary_check 노드가 MCP에 넘길 때만 필요하므로 상태가 아니라 여기에 둔다 (D13, D14).
    """

    desired_salary: int | None = None  # 지원자가 안 적었으면 None → not_provided (D14 보완)
