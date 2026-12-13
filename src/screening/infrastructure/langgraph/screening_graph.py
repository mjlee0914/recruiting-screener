"""evaluate skill = 과제 심사 그래프 조립.

START → supervisor ─┬→ doc_verify   → supervisor
                    ├→ salary_check → supervisor
                    └→ tech_review ∥ hr_review → peer_critique → reconcile
                                                                    ├ 합의 / 2회 도달 → build_card
                                                                    └ 미합의 & 2회 미만 → supervisor (재검토)
build_card → approval(⏸ interrupt) ─ 승인 → publish_notion(멱등) → END
                                    └ 반려 → END
"""
from langgraph.graph import END, START, StateGraph

from src.screening.domain.service.ports import (
    CardPublisherPort,
    ResumeSourcePort,
    SalaryBandPort,
)
from src.screening.domain.state import CandidateScreeningState, ScreeningContext
from src.screening.infrastructure.langgraph.nodes.approval_publish import (
    after_approval,
    approval,
    make_publish_notion,
)
from src.screening.infrastructure.langgraph.nodes.build_card import make_build_card
from src.screening.infrastructure.langgraph.nodes.doc_verify import make_doc_verify
from src.screening.infrastructure.langgraph.nodes.reviews import (
    make_peer_critique,
    make_reviewer,
)
from src.screening.infrastructure.langgraph.nodes.routing import (
    after_reconcile,
    route_from_supervisor,
)
from src.screening.infrastructure.langgraph.nodes.salary_check import make_salary_check
from src.screening.infrastructure.langgraph.nodes.supervisor_reconcile import (
    make_supervisor,
    reconcile,
)
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort


def build_screening_graph(
    *,
    resume_source: ResumeSourcePort,
    salary_band: SalaryBandPort,
    card_publisher: CardPublisherPort,
    llm: ScreeningLLMPort,
    role_spec: dict,
    checkpointer=None,
):
    g = StateGraph(CandidateScreeningState, context_schema=ScreeningContext)

    g.add_node("supervisor", make_supervisor(llm))
    g.add_node("doc_verify", make_doc_verify(resume_source, llm))
    g.add_node("salary_check", make_salary_check(salary_band))
    g.add_node("tech_review", make_reviewer("tech", llm, role_spec))
    g.add_node("hr_review", make_reviewer("hr", llm, role_spec))
    g.add_node("peer_critique", make_peer_critique(llm, role_spec))
    g.add_node("reconcile", reconcile)
    g.add_node("build_card", make_build_card(llm))
    g.add_node("approval", approval)
    g.add_node("publish_notion", make_publish_notion(card_publisher))

    g.add_edge(START, "supervisor")
    g.add_conditional_edges(
        "supervisor", route_from_supervisor, ["doc_verify", "salary_check", "tech_review", "hr_review"]
    )
    g.add_edge("doc_verify", "supervisor")
    g.add_edge("salary_check", "supervisor")
    g.add_edge(["tech_review", "hr_review"], "peer_critique")  # 둘 다 끝나야 진행
    g.add_edge("peer_critique", "reconcile")
    g.add_conditional_edges("reconcile", after_reconcile, ["build_card", "supervisor"])
    g.add_edge("build_card", "approval")
    g.add_conditional_edges("approval", after_approval, ["publish_notion", END])
    g.add_edge("publish_notion", END)

    return g.compile(checkpointer=checkpointer)
