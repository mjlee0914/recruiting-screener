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
    """앱이 뜨면 바로 1회 확인. wiring은 추출기를 붙이므로 JSON 없는 PDF도 시작된다."""
    inbox = FakeResumeInbox()
    inbox.add_pdf(PDF_ID, "C001.pdf")
    inbox.add_form("form-1", "C001.json", FORM)
    inbox.add_pdf("resumes/C003.pdf", "C003.pdf")  # JSON 없음 → fake LLM으로 추출
    app = create_app(settings(drive_inbox_owner="alice", drive_poll_interval_s=3600, drive_inbox_settle_s=0), inbox=inbox)
    with TestClient(app) as client:
        poller = client.app.state.screening_service.inbox_poller
        for _ in range(50):  # 시작하자마자 1회 확인
            if poller.status.started:
                break
            client.portal.call(asyncio.sleep, 0.05)
        assert poller.status.started == 2 and poller.status.from_resume == 1
        page = client.get("/candidates", headers={"X-User-Id": "alice"}).text
        assert "Google Drive 접수함" in page and 'href="/candidates/' in page
        other = client.get("/candidates", headers={"X-User-Id": "bob"}).text
        assert "Google Drive 접수함" not in other and 'href="/candidates/' not in other  # 남의 것 안 보임


# ── 지원서 JSON 없이 PDF만 (D14 보완 2) ──
class StubExtractor:
    def __init__(self, fail_times: int = 0, years: float | None = 3.0):
        self.calls, self.fail_times, self.years = 0, fail_times, years

    async def extract(self, file_ref):
        from src.screening.domain.service.ports import ExtractedApplication

        self.calls += 1
        if self.calls <= self.fail_times:
            raise RuntimeError("llm down")
        return ExtractedApplication(declared_years_of_exp=self.years, desired_salary=None, available_in_weeks=None)


def test_pdf_only_is_screened_from_resume():
    async def t(service, inbox, claims, poller):
        poller.extractor = StubExtractor()
        inbox.add_pdf(PDF_ID, "홍길동_이력서.pdf")
        [thread_id] = await poller.poll_once()
        await service.wait(thread_id)
        d = await service.get_dossier("alice", thread_id)
        assert d["application_source"] == "resume" and d["years_of_exp"] == 3.0
        assert d["salary_position"] == "not_provided"
        assert d["candidate_alias"].startswith("D-")
        assert poller.status.from_resume == 1
    run(t)


def test_form_wins_over_extraction():
    async def t(service, inbox, claims, poller):
        ex = StubExtractor()
        poller.extractor = ex
        inbox.add_pdf(PDF_ID, "C001.pdf")
        inbox.add_form("form-1", "C001.json", FORM)
        [thread_id] = await poller.poll_once()
        await service.wait(thread_id)
        d = await service.get_dossier("alice", thread_id)
        assert ex.calls == 0 and d["application_source"] == "form" and d["years_of_exp"] == 4.9
    run(t)


def test_extract_failure_retries_then_stops():
    async def t(service, inbox, claims, poller):
        ex = StubExtractor(fail_times=99)
        poller.extractor = ex
        inbox.add_pdf(PDF_ID, "C001.pdf")
        for _ in range(5):
            assert await poller.poll_once() == []
        assert ex.calls == 3  # 3번 실패 후 멈춤 (LLM 비용 폭주 방지)
        assert poller.status.extract_failed == 1
        assert not await claims.is_claimed(PDF_ID)  # 실패하면 claim을 풀어 둠
        inbox.add_form("form-1", "C001.json", FORM)  # 지원서를 올리면 그것으로 시작
        assert len(await poller.poll_once()) == 1
    run(t)


def test_extract_recovers_after_transient_failure():
    async def t(service, inbox, claims, poller):
        poller.extractor = StubExtractor(fail_times=1)
        inbox.add_pdf(PDF_ID, "C001.pdf")
        assert await poller.poll_once() == []
        assert len(await poller.poll_once()) == 1
    run(t)


# ── 포트폴리오: '<이력서 이름>_무엇.pdf'는 같은 지원자의 추가 서류 ──
C012_FORM = {"candidate_alias": "C012", "declared_years_of_exp": 2.8, "desired_salary": 5000, "available_in_weeks": 4}


def test_group_documents_attaches_portfolio_to_resume():
    from src.screening.application.inbox_poller import group_documents
    from src.screening.domain.service.ports import InboxFile

    pdf = "application/pdf"
    files = [InboxFile("p", "C012_portfolio.pdf", pdf), InboxFile("r", "C012.pdf", pdf),
             InboxFile("x", "C012_portfolio_v2.pdf", pdf), InboxFile("o", "only_name.pdf", pdf)]
    groups = group_documents(files)
    assert [f.file_id for f in groups["r"]] == ["r", "p", "x"]  # 이력서 먼저, 추가 서류는 이름 순
    assert [f.file_id for f in groups["o"]] == ["o"]  # 앞부분 이름의 이력서가 없으면 독립 지원자


def test_portfolio_is_screened_with_resume_not_separately():
    async def t(service, inbox, claims, poller):
        inbox.add_pdf("resumes/C012.pdf", "C012.pdf")
        inbox.add_pdf("resumes/C012_portfolio.pdf", "C012_portfolio.pdf")
        inbox.add_form("form-12", "C012.json", C012_FORM)
        started = await poller.poll_once()
        assert len(started) == 1 and poller.status.with_portfolio == 1  # 지원자 1명
        await service.wait(started[0])
        d = await service.get_dossier("alice", started[0])
        assert d["documents"] == ["이력서", "포트폴리오"]
        assert await claims.is_claimed("resumes/C012_portfolio.pdf")
        assert await poller.poll_once() == []  # 다음 주기에도 포트폴리오를 따로 심사하지 않음
    run(t)


def test_cover_letter_is_labeled_as_its_own_kind():
    """자기소개서는 '포트폴리오'가 아니라 '자기소개서'로 표시하고, 상태에는 종류 낱말만 남긴다 (파일 이름 X)."""
    async def t(service, inbox, claims, poller):
        inbox.add_pdf("resumes/C012.pdf", "문가람_경력기술서.pdf")
        inbox.add_pdf("resumes/C012_portfolio.pdf", "문가람_자기소개서.pdf")
        inbox.add_form("form-12", "문가람_경력기술서.json", C012_FORM)
        started = await poller.poll_once()
        assert len(started) == 1
        assert poller.status.entries[0].documents == ("이력서", "자기소개서")
        await service.wait(started[0])
        d = await service.get_dossier("alice", started[0])
        assert d["documents"] == ["이력서", "자기소개서"] and len(d["document_fact_counts"]) == 2
        values = (await service.graph.aget_state({"configurable": {"thread_id": started[0]}})).values
        assert values["document_kinds"] == ["이력서", "자기소개서"]
        assert "문가람" not in str(values)
    run(t)


def test_waits_for_settle_time_then_late_portfolio_is_only_reported():
    async def t(service, inbox, claims, poller):
        poller.settle_s = 3600
        inbox.add_pdf("resumes/C012.pdf", "C012.pdf")
        inbox.add_form("form-12", "C012.json", C012_FORM)
        assert await poller.poll_once() == [] and poller.status.settling == 1  # 방금 올라와 기다림
        poller.settle_s = 0
        started = await poller.poll_once()
        assert len(started) == 1
        inbox.add_pdf("resumes/C012_portfolio.pdf", "C012_portfolio.pdf")  # 심사 시작 뒤에 올라옴
        assert await poller.poll_once() == []  # 따로 심사하지 않음
        assert poller.status.late_attachments == 1
        await poller.poll_once()
        assert poller.status.late_attachments == 1  # 한 번만 센다
    run(t)


def test_inbox_view_lists_groups_without_file_names():
    """접수함 보기: 지원자별 묶음·서류 종류·상태를 보여 주되 파일 이름(실명 가능)은 화면에 내지 않는다."""
    inbox = FakeResumeInbox()
    inbox.add_pdf("resumes/C012.pdf", "홍길동.pdf")
    inbox.add_pdf("resumes/C012_portfolio.pdf", "홍길동_portfolio.pdf")
    inbox.add_form("form-12", "홍길동.json", C012_FORM)
    app = create_app(settings(drive_inbox_owner="alice", drive_poll_interval_s=3600, drive_inbox_settle_s=0), inbox=inbox)
    with TestClient(app) as client:
        poller = client.app.state.screening_service.inbox_poller
        for _ in range(50):
            if poller.status.started:
                break
            client.portal.call(asyncio.sleep, 0.05)
        entry = poller.status.entries[0]
        assert entry.state == "started" and entry.documents == ("이력서", "포트폴리오") and entry.has_form
        page = client.get("/jobs/backend-engineer?view=inbox", headers={"X-User-Id": "alice"}).text
        assert "홍길동" not in page  # 파일 이름은 안 보임
        assert f'href="/candidates/{entry.thread_id}"' in page and "이력서 · 포트폴리오 · 지원서" in page
        other = client.get("/jobs/backend-engineer?view=inbox", headers={"X-User-Id": "bob"}).text
        assert "?view=inbox" not in other and "자동 접수" not in other and 'href="/candidates/' not in other


def test_group_documents_with_real_world_file_names():
    """실제 파일 이름 습관: 서류 종류 낱말을 빼고 같은 이름이 남으면 한 지원자 (2026-12-14 실전 테스트에서 발견)."""
    from src.screening.application.inbox_poller import group_documents, person_key
    from src.screening.domain.service.ports import InboxFile

    assert person_key("윤재희_이력서.pdf") == person_key("윤재희_포트폴리오.pdf") == "윤재희"
    assert person_key("이력서_한지원.pdf") == "한지원"
    assert person_key("남궁현_이력서_2026.pdf") == "남궁현"
    assert person_key("임도현 resume.pdf") == "임도현"
    assert person_key("Baek_Seunga_CV.pdf") == "baek_seunga"
    assert person_key("차유빈_resume_backend_portfolio.pdf") == person_key("차유빈_resume_backend.pdf")

    pdf = "application/pdf"
    names = ["윤재희_포트폴리오.pdf", "윤재희_이력서.pdf", "문가람_자기소개서.pdf", "문가람_경력기술서.pdf",
             "서태윤.pdf", "이력서_한지원.pdf", "차유빈_resume_backend.pdf", "차유빈_resume_backend_portfolio.pdf"]
    groups = group_documents([InboxFile(n, n, pdf) for n in names])
    as_titles = sorted([f.title for f in docs] for docs in groups.values())
    assert as_titles == sorted([
        ["윤재희_이력서.pdf", "윤재희_포트폴리오.pdf"],  # 이력서가 대표, 포트폴리오는 추가 서류
        ["문가람_경력기술서.pdf", "문가람_자기소개서.pdf"],
        ["서태윤.pdf"],
        ["이력서_한지원.pdf"],
        ["차유빈_resume_backend.pdf", "차유빈_resume_backend_portfolio.pdf"],
    ])
