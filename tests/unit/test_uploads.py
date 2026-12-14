"""화면 업로드: 첨부 파일 검사 → Drive 접수함에 올림 → 접수함 poller가 바로 심사 시작."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from src.main import create_app
from src.screening.application.inbox_poller import (
    DriveInboxPoller,
    group_documents,
    kinds_of,
)
from src.screening.application.uploads import (
    MAX_UPLOAD_BYTES,
    UploadDocument,
    build_documents,
    new_upload_key,
    upload_titles,
)
from src.screening.domain.service.ports import InboxFile
from src.screening.infrastructure.mcp.fakes import FakeResumeInbox
from src.screening.infrastructure.repositories.inbox_claim import (
    InMemoryInboxClaimRepository,
)
from src.shared.core.config import REPO_ROOT, Settings
from src.shared.core.exceptions import InboxUploadError, InvalidUpload
from src.wiring import screening_runtime

RESUMES = REPO_ROOT / "data" / "synthetic" / "resumes"
RESUME_PDF = (RESUMES / "C001.pdf").read_bytes()
PORTFOLIO_PDF = (RESUMES / "C012_portfolio.pdf").read_bytes()
ALICE = {"X-User-Id": "alice"}


def settings(tmp_path, **kw) -> Settings:
    # data_dir = 업로드 폴더 → fake 이력서 소스가 올린 파일을 읽는다. settle은 일부러 길게 (업로드는 기다리지 않아야 함)
    return Settings(llm_backend="fake", salary_backend="fake", resume_source="fake", card_publisher="fake",
                    database_url=None, data_dir=tmp_path, drive_inbox_settle_s=3600, **kw)


# ── 검사와 파일 이름 ──
@pytest.mark.parametrize(("content", "code"), [
    (b"", "UPLOAD_EMPTY"),
    (b"PK\x03\x04 not a pdf", "UPLOAD_NOT_PDF"),
    (b"%PDF-" + b"0" * MAX_UPLOAD_BYTES, "UPLOAD_TOO_LARGE"),
])
def test_rejects_bad_files(content, code):
    with pytest.raises(InvalidUpload) as e:
        build_documents(content, [])
    assert e.value.code == code


def test_too_many_extras():
    with pytest.raises(InvalidUpload) as e:
        build_documents(RESUME_PDF, [(f"p{i}.pdf", PORTFOLIO_PDF) for i in range(5)])
    assert e.value.code == "UPLOAD_TOO_MANY"


def test_titles_keep_kind_but_not_original_name_and_group_together():
    docs = build_documents(RESUME_PDF, [("홍길동_포트폴리오.pdf", PORTFOLIO_PDF), ("홍길동_cover_letter.pdf", PORTFOLIO_PDF),
                                        ("홍길동_기타.pdf", PORTFOLIO_PDF)])
    assert [d.kind for d in docs] == ["이력서", "포트폴리오", "자기소개서", "첨부 서류"]
    titles = upload_titles(docs, "web20261213")  # 숫자뿐인 키여도 연도로 보고 지우지 않게 'web'을 붙인다
    assert titles == ["web20261213_이력서.pdf", "web20261213_포트폴리오.pdf", "web20261213_자기소개서.pdf",
                      "web20261213_첨부.pdf"]
    assert not any("홍길동" in t for t in titles)
    files = [InboxFile(str(i), t, "application/pdf") for i, t in enumerate(titles)]
    other = [InboxFile("x", f"{new_upload_key()}_이력서.pdf", "application/pdf")]  # 다른 업로드는 다른 묶음
    groups = group_documents(files + other)
    assert len(groups) == 2 and groups["0"][0].file_id == "0"  # 이력서가 대표
    assert sorted(kinds_of(groups["0"])) == sorted(["이력서", "포트폴리오", "자기소개서", "첨부 서류"])


# ── poller ──
def run(tmp_path, test):
    async def main():
        async with screening_runtime(settings(tmp_path)) as service:
            inbox, claims = FakeResumeInbox(upload_dir=tmp_path), InMemoryInboxClaimRepository()
            poller = DriveInboxPoller(inbox=inbox, claims=claims, service=service, owner_id="alice",
                                      extractor=None, settle_s=3600)
            await test(service, inbox, claims, poller)
            await poller.aclose()
    asyncio.run(main())


def test_upload_starts_screening_without_settle_wait(tmp_path):
    from tests.unit.test_inbox_poller import StubExtractor

    async def t(service, inbox, claims, poller):
        poller.extractor = StubExtractor()
        docs = [UploadDocument("이력서", RESUME_PDF), UploadDocument("포트폴리오", PORTFOLIO_PDF)]
        assert await poller.submit_upload(docs) == 2
        await asyncio.gather(*poller._background)  # 업로드 직후 확인
        assert poller.status.started == 1 and poller.status.with_portfolio == 1
        [entry] = poller.status.entries
        await service.wait(entry.thread_id)
        d = await service.get_dossier("alice", entry.thread_id)
        assert d["documents"] == ["이력서", "포트폴리오"] and d["application_source"] == "resume"

        inbox.add_pdf("resumes/C003.pdf", "누군가_이력서.pdf")  # Drive에 직접 올린 파일은 여전히 settle을 기다린다
        assert await poller.poll_once() == [] and poller.status.settling == 1
    run(tmp_path, t)


def test_partial_upload_failure_is_cleaned_up_and_never_screened(tmp_path):
    async def t(service, inbox, claims, poller):
        inbox.fail_upload_after = 1  # 이력서는 올라가고 포트폴리오에서 실패
        docs = [UploadDocument("이력서", RESUME_PDF), UploadDocument("포트폴리오", PORTFOLIO_PDF)]
        with pytest.raises(InboxUploadError):
            await poller.submit_upload(docs)
        assert inbox.trashed == ["uploads/1.pdf"]
        assert await claims.is_claimed("uploads/1.pdf")  # 휴지통 이동이 실패했어도 따로 심사되지 않는다
        assert not poller._background
    run(tmp_path, t)


# ── 화면 ──
def test_upload_page_flow(tmp_path):
    inbox = FakeResumeInbox(upload_dir=tmp_path)
    app = create_app(settings(tmp_path, drive_inbox_owner="alice", drive_poll_interval_s=3600), inbox=inbox)
    with TestClient(app) as client:
        poller = client.app.state.screening_service.inbox_poller
        page = client.get("/jobs/backend-engineer", headers=ALICE).text
        assert 'action="/jobs/backend-engineer/uploads"' in page and 'enctype="multipart/form-data"' in page
        assert 'action="/jobs/backend-engineer/uploads"' not in client.get("/jobs/backend-engineer", headers={"X-User-Id": "bob"}).text

        files = [("resume", ("홍길동_이력서.pdf", RESUME_PDF, "application/pdf")),
                 ("extras", ("홍길동_포트폴리오.pdf", PORTFOLIO_PDF, "application/pdf"))]
        r = client.post("/jobs/backend-engineer/uploads", files=files, headers=ALICE, follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"] == "/jobs/backend-engineer?view=inbox&uploaded=2"
        for _ in range(100):
            if poller.status.started:
                break
            client.portal.call(asyncio.sleep, 0.05)
        assert poller.status.started == 1
        assert all("홍길동" not in f.title for f in inbox.files)  # Drive에도 원래 이름을 남기지 않는다

        page = client.get(r.headers["location"], headers=ALICE).text
        assert "서류 2개를 Drive 접수함에 올렸습니다" in page and "홍길동" not in page

        # 빈 추가 서류 칸 (브라우저는 이름 없는 빈 파일을 보낸다)
        empty_extra = [("resume", ("a.pdf", RESUME_PDF, "application/pdf")), ("extras", ("", b"", "application/octet-stream"))]
        r = client.post("/jobs/backend-engineer/uploads", files=empty_extra, headers=ALICE, follow_redirects=False)
        assert r.headers["location"].endswith("uploaded=1")

        bad = [("resume", ("resume.pdf", b"<html>not a pdf</html>", "application/pdf"))]
        r = client.post("/jobs/backend-engineer/uploads", files=bad, headers=ALICE, follow_redirects=False)
        assert r.headers["location"] == "/jobs/backend-engineer?upload_error=UPLOAD_NOT_PDF"
        assert "PDF 파일만 올릴 수 있습니다" in client.get(r.headers["location"], headers=ALICE).text

        # 접수함 소유자가 아니면 올릴 수 없다
        r = client.post("/jobs/backend-engineer/uploads", files=files, headers={"X-User-Id": "bob"}, follow_redirects=False)
        assert r.status_code == 404
        assert client.post("/jobs/frontend-engineer/uploads", files=files, headers=ALICE).status_code == 404


def test_upload_limits_at_parse_time(tmp_path):
    inbox = FakeResumeInbox(upload_dir=tmp_path)
    app = create_app(settings(tmp_path, drive_inbox_owner="alice", drive_poll_interval_s=3600), inbox=inbox)
    with TestClient(app) as client:
        many = [("resume", ("r.pdf", RESUME_PDF, "application/pdf"))] + \
               [("extras", (f"p{i}.pdf", PORTFOLIO_PDF, "application/pdf")) for i in range(10)]
        r = client.post("/jobs/backend-engineer/uploads", files=many, headers=ALICE, follow_redirects=False)
        assert r.headers["location"] == "/jobs/backend-engineer?upload_error=UPLOAD_TOO_MANY"
        no_resume = [("extras", ("p.pdf", PORTFOLIO_PDF, "application/pdf"))]
        r = client.post("/jobs/backend-engineer/uploads", files=no_resume, headers=ALICE, follow_redirects=False)
        assert r.headers["location"] == "/jobs/backend-engineer?upload_error=UPLOAD_EMPTY"
        assert inbox.uploads == 0  # 검사에 걸리면 Drive에 아무것도 올리지 않는다
