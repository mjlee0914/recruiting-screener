"""조건부 엣지: 다음에 어느 노드로 갈지 '코드'로 정한다 (D5. LLM이 정하지 않음 → 2회 제한 보장)."""
from typing import Literal

from src.screening.domain.policies import MAX_RECONCILIATION_ATTEMPTS
from src.screening.domain.state import CandidateScreeningState


def route_from_supervisor(
    state: CandidateScreeningState,
) -> Literal["doc_verify", "salary_check"] | list[str]:
    """아직 비어 있는 칸을 보고 다음 일을 고른다."""
    if "resume_facts" not in state:
        return "doc_verify"
    if "salary_check" not in state:
        return "salary_check"
    return ["tech_review", "hr_review"]  # 목록을 돌려주면 두 노드가 동시에(병렬) 실행된다


def after_reconcile(state: CandidateScreeningState) -> Literal["build_card", "supervisor"]:
    """reconcile 다음 경로 (과제 요구사항 5번).

    - 합의 → build_card
    - 미합의 & 재검토 횟수 < 2 → supervisor (재검토 지시)
    - 미합의 & 재검토 횟수 = 2 → build_card (미해결 쟁점을 명시하고 종료)
    """
    if state["is_consensus"]:
        return "build_card"
    if state["reconciliation_attempts"] >= MAX_RECONCILIATION_ATTEMPTS:
        return "build_card"
    return "supervisor"
