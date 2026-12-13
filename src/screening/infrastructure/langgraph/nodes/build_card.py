"""검토 카드 노드: AI 권고 결정 + 안전 가드 + 면접 질문 3개.

가드는 LLM이 아니라 코드다. LLM이 PASS라고 해도 아래 경우엔 HOLD로 내린다:
- 추출된 사실이 하나도 없음 (스캔본·파일 없음) → 근거 없이 합격/불합격 판단 금지
- 인젝션 의심 (숨은 글씨) → PASS 금지
결정은 사람 승인 전까지 'AI 권고'다 (D16). 자동 탈락 없음.
"""
from src.screening.domain.enums import FinalDecision
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import open_issues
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


def make_build_card(llm: ScreeningLLMPort):
    async def build_card(state: CandidateScreeningState) -> dict:
        issues = [
            {"issue_code": c["issue_code"], "summary": c["summary"], "source": c["source"]}
            for c in open_issues(state)
        ]
        questions = await llm.interview_questions(issues)
        return {
            "final_decision": decide(state),
            "interview_questions": [q.model_dump() for q in questions.questions],
        }

    return build_card
