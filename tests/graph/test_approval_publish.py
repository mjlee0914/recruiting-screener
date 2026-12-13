"""승인(interrupt) / 발행(멱등) 분리 테스트 (§9 'Notion 중복 방지').

통과 기준: 승인 전 0회, 반려 시 0회, 승인 후 정확히 1회.
재개를 두 번 해도, 과거 체크포인트에서 포크해 발행 노드를 다시 돌려도 1회.
"""
import uuid

import pytest
import yaml
from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command

from src.screening.domain.enums import FinalDecision
from src.screening.domain.state import ScreeningContext
from src.screening.infrastructure.langgraph.fake_llm import ScriptedLLM, review
from src.screening.infrastructure.langgraph.screening_graph import build_screening_graph
from src.screening.infrastructure.mcp.fakes import (
    FakeCardPublisher,
    FakeResumeSource,
    FakeSalaryBand,
    load_bands,
)
from src.shared.core.config import Settings

SETTINGS = Settings()
ROLE_SPEC = yaml.safe_load(SETTINGS.role_spec_path.read_text(encoding="utf-8"))
START = {
    "candidate_ref": "C001",
    "resume_files": ["resumes/C001.pdf"],
    "candidate_alias": "C001",
    "target_role": "backend-engineer",
    "years_of_exp": 4.9,
    "available_in_weeks": 4,
}


@pytest.fixture
def setup():
    publisher = FakeCardPublisher()
    graph = build_screening_graph(
        resume_source=FakeResumeSource(SETTINGS.data_dir),
        salary_band=FakeSalaryBand(load_bands(SETTINGS.role_spec_path)),
        card_publisher=publisher,
        llm=ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")]),
        role_spec=ROLE_SPEC,
        checkpointer=InMemorySaver(),
    )
    config = {"configurable": {"thread_id": str(uuid.uuid4())}}
    return graph, publisher, config


async def run_to_approval(graph, config):
    await graph.ainvoke(START, config, context=ScreeningContext(desired_salary=5400))
    return await graph.aget_state(config)


async def test_stops_before_publish_until_approved(setup):
    graph, publisher, config = setup
    snapshot = await run_to_approval(graph, config)

    assert snapshot.next == ("approval",)
    assert snapshot.values.get("notion_url") is None
    assert publisher.create_count == 0
    assert snapshot.interrupts[0].value["candidate_alias"] == "C001"


async def test_approve_publishes_exactly_once(setup):
    graph, publisher, config = setup
    await run_to_approval(graph, config)

    final = await graph.ainvoke(Command(resume={"action": "approve"}), config)
    assert final["notion_url"]
    assert final["approval"]["decision"] == FinalDecision.PASS
    assert publisher.create_count == 1

    # 같은 승인을 한 번 더 보내도 (이미 END) 새로 발행되지 않는다
    await graph.ainvoke(Command(resume={"action": "approve"}), config)
    assert publisher.create_count == 1


async def test_reject_never_publishes(setup):
    graph, publisher, config = setup
    await run_to_approval(graph, config)

    final = await graph.ainvoke(Command(resume={"action": "reject", "comment": "보류"}), config)
    assert final.get("notion_url") is None
    assert publisher.create_count == 0


async def test_fork_from_past_checkpoint_does_not_duplicate(setup):
    graph, publisher, config = setup
    await run_to_approval(graph, config)
    await graph.ainvoke(Command(resume={"action": "approve"}), config)

    # time travel: notion_url이 비어 있던 '발행 직전' 체크포인트로 돌아가 다시 실행
    history = [s async for s in graph.aget_state_history(config)]
    before_publish = next(s for s in history if s.next == ("publish_notion",))
    assert before_publish.values.get("notion_url") is None
    forked = await graph.ainvoke(None, before_publish.config)

    assert forked["notion_url"]
    assert publisher.create_count == 1  # 외부 멱등 키 조회 덕분에 새 페이지 없음


async def test_human_can_override_decision_and_questions(setup):
    graph, _, config = setup
    await run_to_approval(graph, config)
    edited = [{"question": "사람이 고친 질문", "targets_issue": "R3"}]
    final = await graph.ainvoke(
        Command(resume={"action": "approve", "decision": "CONDITIONAL", "interview_questions": edited}),
        config,
    )
    assert final["final_decision"] == FinalDecision.PASS  # AI 권고는 그대로 남고
    assert final["approval"]["decision"] == FinalDecision.CONDITIONAL  # 사람 결정은 따로 기록
    assert final["interview_questions"] == edited
