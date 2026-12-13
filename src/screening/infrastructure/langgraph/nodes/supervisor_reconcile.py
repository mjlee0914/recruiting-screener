"""supervisor(재검토 지시) + reconcile(합의 판정) 노드.

라우팅 결정은 여기서 하지 않는다. 다음에 어디로 갈지는 routing.py의 조건부 엣지가 정한다 (D5).
supervisor의 LLM은 재검토 지시문만 쓴다.
"""
from src.screening.domain.enums import ConflictSource, IssueCode
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import (
    conflict,
    llm_error,
    open_issues,
)
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort


def make_supervisor(llm: ScreeningLLMPort):
    async def supervisor(state: CandidateScreeningState) -> dict:
        # reconcile에서 미합의로 돌아온 경우에만 할 일이 있다: 횟수 +1, 재검토 지시문 작성
        if state.get("is_consensus") is False:
            issues = [{"issue_code": c["issue_code"], "summary": c["summary"]} for c in open_issues(state)]
            update = {"reconciliation_attempts": state.get("reconciliation_attempts", 0) + 1}
            try:
                update["review_feedback"] = await llm.supervisor_feedback(issues)
            except Exception as e:  # noqa: BLE001 — 지시문은 코드로 만든 기본 문장으로 대신
                codes = ", ".join(i["issue_code"] for i in issues) or "의견 차이"
                update["review_feedback"] = f"다음 쟁점의 근거를 이력서에서 다시 확인하세요: {codes}"
                update["errors"] = llm_error(state, "supervisor", e)
            return update
        if "reconciliation_attempts" not in state:  # 첫 방문: 기본값 채우기
            return {"reconciliation_attempts": 0, "review_feedback": None, "errors": []}
        return {}

    return supervisor


async def reconcile(state: CandidateScreeningState) -> dict:
    tech_v = state["peer_critique"]["tech"]["verdict"]
    hr_v = state["peer_critique"]["hr"]["verdict"]
    attempt = state.get("reconciliation_attempts", 0)

    if tech_v != hr_v:  # 의견 차이를 쟁점으로 기록
        return {
            "is_consensus": False,
            "conflict_reasons": [
                conflict(attempt, ConflictSource.RECONCILE, IssueCode.VERDICT_MISMATCH,
                         f"실무 리드 {tech_v} / HR {hr_v}")
            ],
        }

    # 합의: 이전 라운드의 의견 차이 기록을 '해결됨'으로 다시 보낸다 (같은 키 → 제자리 덮어쓰기)
    resolved = [
        {**c, "resolved": True}
        for c in state.get("conflict_reasons", [])
        if c["issue_code"] == IssueCode.VERDICT_MISMATCH
    ]
    return {"is_consensus": True, "conflict_reasons": resolved}
