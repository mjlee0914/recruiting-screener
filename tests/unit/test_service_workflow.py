"""application(ScreeningService)은 WorkflowPort만 안다 → LangGraph 없이 가짜 워크플로로 테스트할 수 있다.

그리고 LangGraph 스냅샷 → WorkflowSnapshot 변환(engine.to_snapshot)을 따로 확인한다.
"""
import asyncio
from types import SimpleNamespace

import pytest

from src.screening.application.service import ScreenCommand, ScreeningService
from src.screening.domain.service.ports import WorkflowSnapshot
from src.screening.infrastructure.langgraph.engine import to_snapshot
from src.screening.infrastructure.repositories.thread_owner import (
    InMemoryThreadOwnerRepository,
)
from src.shared.core.exceptions import NotAwaitingApproval

CMD = ScreenCommand(candidate_alias="C001", target_role="backend-engineer", resume_files=["r.pdf"],
                    declared_years_of_exp=4.9, desired_salary=5400, available_in_weeks=4)


class FakeWorkflow:
    """심사를 돌리지 않고, 정해 둔 스냅샷만 돌려주는 워크플로."""

    def __init__(self, snapshot: WorkflowSnapshot):
        self.current = snapshot
        self.started: list[dict] = []
        self.answers: list[dict] = []

    async def start(self, thread_id, state, context):
        self.started.append(state)

    async def snapshot(self, thread_id):
        return self.current

    async def resume_approval(self, thread_id, answer):
        self.answers.append(answer)
        self.current = WorkflowSnapshot(values={**self.current.values, "approval": {"action": "approve"}},
                                        running=False, awaiting_approval=False)


AWAITING = WorkflowSnapshot(values={"candidate_alias": "C001", "final_decision": "PASS"},
                            running=True, awaiting_approval=True, step_label="승인 대기")


async def _screen(workflow) -> tuple[ScreeningService, str]:
    service = ScreeningService(workflow=workflow, owners=InMemoryThreadOwnerRepository())
    thread_id = await service.screen("alice", CMD)
    await service.wait(thread_id)
    return service, thread_id


def test_service_reads_status_from_workflow_snapshot():
    async def scenario():
        workflow = FakeWorkflow(AWAITING)
        service, thread_id = await _screen(workflow)
        dossier = await service.get_dossier("alice", thread_id)
        assert workflow.started[0]["candidate_alias"] == "C001"
        assert "desired_salary" not in workflow.started[0]  # 희망 연봉은 상태로 넘기지 않는다
        assert (dossier["status"], dossier["current_step"]) == ("awaiting_approval", "승인 대기")

    asyncio.run(scenario())


def test_approve_only_when_awaiting_and_only_once():
    async def scenario():
        workflow = FakeWorkflow(AWAITING)
        service, thread_id = await _screen(workflow)
        await service.approve("alice", thread_id, {"action": "approve"})
        with pytest.raises(NotAwaitingApproval):  # 두 번째 승인은 거절
            await service.approve("alice", thread_id, {"action": "approve"})
        assert len(workflow.answers) == 1

    asyncio.run(scenario())


def test_langgraph_snapshot_is_translated():
    awaiting = to_snapshot(SimpleNamespace(values={"x": 1}, next=("approval",)))
    running = to_snapshot(SimpleNamespace(values={}, next=("doc_verify",)))
    done = to_snapshot(SimpleNamespace(values=None, next=()))

    assert (awaiting.awaiting_approval, awaiting.running, awaiting.step_label) == (True, True, "승인 대기")
    assert (running.awaiting_approval, running.running, running.step_label) == (False, True, "서류 검증 중")
    assert (done.running, done.step_label, done.values) == (False, None, {})


def test_dossier_document_links_follow_document_order():
    class LinkSource:
        async def fetch(self, file_ref):
            raise AssertionError("링크를 만들 때 파일을 읽지 않는다")

        def view_url(self, file_ref):
            return None if file_ref == "no-link" else f"https://example.com/{file_ref}"

    async def scenario():
        values = {**AWAITING.values, "resume_files": ["r1", "no-link"], "document_kinds": ["이력서", "포트폴리오"]}
        workflow = FakeWorkflow(WorkflowSnapshot(values=values, running=True, awaiting_approval=True))
        service = ScreeningService(workflow=workflow, owners=InMemoryThreadOwnerRepository(),
                                   resume_source=LinkSource())
        thread_id = await service.screen("alice", CMD)
        await service.wait(thread_id)
        dossier = await service.get_dossier("alice", thread_id)
        assert dossier["documents"] == ["이력서", "포트폴리오"]
        assert dossier["document_links"] == ["https://example.com/r1", None]

        bare = ScreeningService(workflow=workflow, owners=InMemoryThreadOwnerRepository())
        bare_id = await bare.screen("alice", CMD)
        assert (await bare.get_dossier("alice", bare_id))["document_links"] == [None, None]

    asyncio.run(scenario())
