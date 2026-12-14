"""WorkflowPort의 LangGraph 구현.

LangGraph에 관한 지식(컴파일된 그래프, thread_id config, Command(resume=), 노드 이름, 스냅샷 객체)은
모두 여기서 끝난다. application에는 엔진과 무관한 WorkflowSnapshot(frozen dataclass)만 넘긴다.
"""
from langgraph.types import Command

from src.screening.domain.service.ports import WorkflowSnapshot
from src.screening.domain.state import ScreeningContext

APPROVAL_NODE = "approval"

# 다음에 실행될 노드 → 화면에 보여 줄 진행 단계
STEP_LABELS = {
    "supervisor": "심사 진행 중",
    "doc_verify": "서류 검증 중",
    "salary_check": "처우 확인 중",
    "tech_review": "교차 검토 중",
    "hr_review": "교차 검토 중",
    "peer_critique": "상호 검토 중",
    "reconcile": "합의 조정 중",
    "build_card": "검토 카드 작성 중",
    APPROVAL_NODE: "승인 대기",
    "publish_notion": "Notion 발행 중",
}


class LangGraphWorkflow:
    def __init__(self, graph, run_config: dict | None = None):
        self._graph = graph  # 컴파일된 심사 그래프 (checkpointer 포함)
        self._run_config = run_config or {}  # 예: Langfuse callbacks

    def _config(self, thread_id: str) -> dict:
        return {**self._run_config, "configurable": {"thread_id": thread_id}}

    async def start(self, thread_id: str, state: dict, context: ScreeningContext) -> None:
        await self._graph.ainvoke(state, self._config(thread_id), context=context)

    async def snapshot(self, thread_id: str) -> WorkflowSnapshot:
        return to_snapshot(await self._graph.aget_state(self._config(thread_id)))

    async def resume_approval(self, thread_id: str, answer: dict) -> None:
        await self._graph.ainvoke(Command(resume=answer), self._config(thread_id))


def to_snapshot(state_snapshot) -> WorkflowSnapshot:
    """LangGraph StateSnapshot → WorkflowSnapshot."""
    next_nodes = tuple(state_snapshot.next or ())
    return WorkflowSnapshot(
        values=dict(state_snapshot.values or {}),
        running=bool(next_nodes),
        awaiting_approval=next_nodes == (APPROVAL_NODE,),
        step_label=STEP_LABELS.get(next_nodes[0]) if next_nodes else None,
    )
