"""사람 승인 노드와 Notion 발행 노드 (D9, D10, D11).

왜 두 노드로 나누나: interrupt()로 멈췄던 노드는 재개될 때 '처음부터 다시' 실행된다.
같은 노드에 발행(부수효과)이 있으면 재개·재시도마다 발행이 반복될 수 있다.
그래서 approval은 interrupt만 하고(부수효과 0), 발행은 다음 노드에서 멱등 키로 한 번만 한다.
"""
from langchain_core.runnables import RunnableConfig
from langgraph.types import interrupt

from src.screening.domain.enums import FinalDecision
from src.screening.domain.policies import publish_idempotency_key
from src.screening.domain.service.ports import CardPublisherPort
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import (
    add_error,
    open_issues,
    open_preferred,
)
from src.shared.core.exceptions import CardPublishError

NODE = "publish_notion"


def approval(state: CandidateScreeningState) -> dict:
    # interrupt 앞에는 아무 부수효과도 두지 않는다 (재개 시 이 줄까지 다시 실행됨)
    answer = interrupt(
        {
            "candidate_alias": state["candidate_alias"],
            "ai_recommendation": state["final_decision"],
            "open_issue_count": len(open_issues(state)),
        }
    )
    # 재개 값은 API가 Pydantic으로 검증해서 넘긴다. 여기서는 필요한 칸만 꺼내 기록
    action = answer["action"]
    decision = answer.get("decision") or state["final_decision"]
    update: dict = {
        "approval": {
            "action": action,
            "decision": FinalDecision(decision).value if action == "approve" else None,
            "comment": answer.get("comment"),
        }
    }
    if answer.get("interview_questions"):  # 사람이 수정한 면접 질문
        update["interview_questions"] = answer["interview_questions"]
    return update


def after_approval(state: CandidateScreeningState) -> str:
    approved = (state.get("approval") or {}).get("action") == "approve"
    return "publish_notion" if approved else "__end__"


def build_card_document(state: CandidateScreeningState) -> dict:
    """Notion에 올릴 내용. 가명·결정·쟁점 코드·면접 질문만 (이름·원문·희망 연봉 없음)."""
    return {
        "candidate_alias": state["candidate_alias"],
        "target_role": state["target_role"],
        "ai_recommendation": state["final_decision"],
        "approved_decision": state["approval"]["decision"],
        "reviewer_comment": state["approval"].get("comment"),
        "tech_summary": state["peer_critique"]["tech"]["summary"],
        "hr_summary": state["peer_critique"]["hr"]["summary"],
        "open_issues": [
            {"issue_code": c["issue_code"], "source": c["source"], "summary": c["summary"]}
            for c in open_issues(state)
        ],
        # 우대 사항은 쟁점 수에 넣지 않고 따로 적는다
        "preferred_unconfirmed": [
            {"issue_code": c["issue_code"], "summary": c["summary"]} for c in open_preferred(state)
        ],
        "interview_questions": state["interview_questions"],
    }


def make_publish_notion(card_publisher: CardPublisherPort):
    async def publish_notion(state: CandidateScreeningState, config: RunnableConfig) -> dict:
        if (state.get("approval") or {}).get("action") != "approve":  # 이중 안전장치
            return {}
        if state.get("notion_url"):  # 상태에 이미 있으면 끝
            return {}

        # 상태는 time travel 포크로 되돌아갈 수 있으므로 외부(Notion)에도 키로 먼저 물어본다 (D11)
        key = publish_idempotency_key(config["configurable"]["thread_id"], state["candidate_ref"])
        try:
            url = await card_publisher.find_by_key(key)
            if url is None:
                url = (await card_publisher.publish(key, build_card_document(state))).url
        except CardPublishError as e:
            return {"errors": add_error(state, NODE, e.code)}
        return {"notion_url": url}

    return publish_notion
