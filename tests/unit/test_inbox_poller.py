"""Drive 접수함 polling: 새 PDF + 지원서 JSON → 자동 심사 시작, 같은 파일은 한 번만."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from src.main import create_app
from src.screening.application.inbox_poller import DriveInboxPoller
from src.screening.infrastructure.mcp.fakes import FakeResumeInbox
from src.screening.infrastructure.repositories.inbox_claim import (
    InMemoryInboxClaimRepository,
)
from src.shared.core.config import Settings
from src.wiring import screening_runtime

PDF_ID = "resumes/C001.pdf"  # fake 이력서 소스는 data/synthetic 기준 경로를 파일 ID로 쓴다
FORM = {"candidate_alias": "C001", "declared_years_of_exp": 4.9, "desired_salary": 5400, "available_in_weeks": 4}


def settings(**kw) -> Settings:
    return Settings(llm_backend="fake", salary_backend="fake", resume_source="fake",
                    card_publisher="fake", database_url=None, **kw)


async def _run(test):
    async with screening_runtime(settings()) as service:
        inbox, claims = FakeResumeInbox(), InMemoryInboxClaimRepository()
        poller = DriveInboxPoller(inbox=inbox, claims=claims, service=service, owner_id="alice")
        await test(service, inbox, claims, poller)


def run(test):
    asyncio.run(_run(test))


def test_pdf_with_form_starts_screening_once():
    async def t(service, inbox, claims, poller):
        inbox.add_pdf(PDF_ID, "C001.pdf")
        inbox.add_form("form-1", "C001.json", FORM)
        started = await poller.poll_once()
        assert len(started) == 1
        await service.wait(started[0])
        d = await service.get_dossier("alice", started[0])
        assert d["candidate_alias"] == "C001"
        assert d["status"] == "awaiting_approval"  # 승인은 자동이 아님
        assert await poller.poll_once() == []  # 다음 주기에도 다시 시작하지 않음
        assert poller.status.started == 1
    run(t)


def test_pdf_waits_until_form_arrives():
    async def t(service, inbox, claims, poller):
        inbox.add_pdf(PDF_ID, "C001.pdf")
        assert await poller.poll_once() == []
        assert poller.status.waiting_for_form == 1
        assert not await claims.is_claimed(PDF_ID)
        inbox.add_form("form-1", "C001.json", FORM)
        assert len(await poller.poll_once()) == 1
        assert poller.status.waiting_for_form == 0
    run(t)


def test_two_pollers_start_only_once():
    async def t(service, inbox, claims, poller):
        inbox.add_pdf(PDF_ID, "C001.pdf")
        inbox.add_form("form-1", "C001.json", FORM)
        other = DriveInboxPoller(inbox=inbox, claims=claims, service=service, owner_id="alice")
        a, b = await asyncio.gather(poller.poll_once(), other.poll_once())
        assert len(a) + len(b) == 1
    run(t)


def test_alias_never_comes_from_file_name():
    async def t(service, inbox, claims, poller):
        inbox.add_pdf(PDF_ID, "홍길동_이력서.pdf")
        inbox.add_form("form-1", "홍길동_이력서.json", {k: v for k, v in FORM.items() if k != "candidate_alias"})
        [thread_id] = await poller.poll_once()
        await service.wait(thread_id)
        alias = (await service.get_dossier("alice", thread_id))["candidate_alias"]
        assert alias.startswith("D-") and "홍길동" not in alias
    run(t)


@pytest.mark.parametrize("bad", [
    {"desired_salary": 5400},  # 경력 없음
    {"declared_years_of_exp": 3, "candidate_alias": "홍길동"},  # 가명에 한글 이름
    {"declared_years_of_exp": 3, "target_role": "designer"},  # 없는 직무
])
def test_invalid_form_is_skipped_and_can_be_fixed(bad):
    async def t(service, inbox, claims, poller):
        inbox.add_pdf(PDF_ID, "C001.pdf")
        inbox.add_form("form-1", "C001.json", bad)
        assert await poller.poll_once() == []
        assert poller.status.invalid_form == 1
        inbox.forms["form-1"] = FORM  # 고쳐서 다시 올림 → 다음 주기에 시작
        assert len(await poller.poll_once()) == 1
    run(t)


def test_drive_failure_is_recorded_without_crash():
    async def t(service, inbox, claims, poller):
        inbox.fail = True
        assert await poller.poll_once() == []
        assert poller.status.last_error == "RESUME_SOURCE_ERROR"
        inbox.fail = False
        inbox.add_pdf(PDF_ID, "C001.pdf")
        inbox.add_form("form-1", "C001.json", FORM)
        assert len(await poller.poll_once()) == 1
        assert poller.status.last_error is None
    run(t)


def test_app_lifespan_runs_poller_and_page_shows_it():
    inbox = FakeResumeInbox()
    inbox.add_pdf(PDF_ID, "C001.pdf")
    inbox.add_form("form-1", "C001.json", FORM)
    app = create_app(settings(drive_inbox_owner="alice", drive_poll_interval_s=3600), inbox=inbox)
    with TestClient(app) as client:
        poller = client.app.state.screening_service.inbox_poller
        for _ in range(50):  # 시작하자마자 1회 확인
            if poller.status.started:
                break
            client.portal.call(asyncio.sleep, 0.05)
        assert poller.status.started == 1
        page = client.get("/candidates", headers={"X-User-Id": "alice"}).text
        assert "Google Drive 접수함" in page and 'href="/candidates/' in page
        other = client.get("/candidates", headers={"X-User-Id": "bob"}).text
        assert "Google Drive 접수함" not in other and 'href="/candidates/' not in other  # 남의 것 안 보임
