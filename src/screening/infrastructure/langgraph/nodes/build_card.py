"""검토 카드 노드: AI 권고 결정 + 안전 가드 + 면접 질문 3개.

가드는 LLM이 아니라 코드다. LLM이 PASS라고 해도 아래 경우엔 HOLD로 내린다:
- 추출된 사실이 하나도 없음 (스캔본·파일 없음) → 근거 없이 합격/불합격 판단 금지
- 인젝션 의심 (숨은 글씨) → PASS 금지
결정은 사람 승인 전까지 'AI 권고'다 (D16). 자동 탈락 없음.
"""
from src.screening.domain.enums import FinalDecision
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import (
    llm_error,
    open_issues,
    open_preferred,
)
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort


def decide(state: CandidateScreeningState) -> FinalDecision:
    if not state.get("is_consensus"):
        decision = FinalDecision.UNRESOLVED
    else:
        decision = FinalDecision(state["peer_critique"]["tech"]["verdict"])

    facts = state["resume_facts"]
    if not facts["facts"]:
        return FinalDecision.HOLD
    if facts["injection_flags"] and decision == FinalDecision.PASS:
        return FinalDecision.HOLD
    return decision


def fallback_questions(issues: list[dict]) -> list[dict]:
    """LLM이 실패했을 때 쓰는 기본 면접 질문 3개 (쟁점 코드 기반, 이력서 내용 없음)."""
    targets = [i["issue_code"] for i in issues if i["issue_code"] not in NON_QUESTION_CODES] or ["R1", "R2", "R3"]
    return [
        {
            "question": f"{targets[n % len(targets)]} 항목과 관련된 경험을 맡은 역할·사용 기술·결과 위주로 구체적으로 설명해 주세요.",
            "targets_issue": targets[n % len(targets)],
        }
        for n in range(3)
    ]


# 면접 질문으로 확인할 수 없는 시스템 쟁점
NON_QUESTION_CODES = {
    "INJECTION_SUSPECTED", "SALARY_UNKNOWN", "REVIEW_INCOMPLETE", "VERDICT_MISMATCH", "QUOTE_UNVERIFIED",
}


def make_build_card(llm: ScreeningLLMPort):
    async def build_card(state: CandidateScreeningState) -> dict:
        # 면접 질문은 핵심 쟁점부터. 질문 3개를 채울 만큼 없을 때만 우대 사항을 덧붙인다
        core = open_issues(state)
        extra = open_preferred(state) if len(core) < 3 else []
        issues = [
            {"issue_code": c["issue_code"], "summary": c["summary"], "source": c["source"]}
            for c in core + extra
        ]
        update: dict = {"final_decision": decide(state).value}
        try:
            questions = (await llm.interview_questions(issues)).questions
            update["interview_questions"] = [q.model_dump() for q in questions]
        except Exception as e:  # noqa: BLE001 — 질문은 쟁점 코드로 만든 기본 질문으로 대신
            update["interview_questions"] = fallback_questions(issues)
            update["errors"] = llm_error(state, "build_card", e)
        return update

    return build_card
