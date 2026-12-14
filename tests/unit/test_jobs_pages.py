"""채용 관리 화면: 홈 → 채용 공고 → 공고별 지원자 목록(단계 탭·필터) → 검토 카드."""
from fastapi.testclient import TestClient

from src.main import create_app
from src.screening.presentation.jobs import filter_dossiers, stage_counts
from src.screening.presentation.pseudonyms import assign_names
from src.shared.core.config import Settings
from tests.integration.test_api import ALICE, BODY, wait_until_ready


def row(alias, status, decision=None, issues=0, missing=0, injection=0):
    return {
        "candidate_alias": alias, "status": status, "ai_recommendation": decision,
        "open_issues": [{}] * issues, "missing": ["x"] * missing, "injection_flag_count": injection,
    }


ROWS = [
    row("C-001", "awaiting_approval", "PASS"),
    row("C-003", "awaiting_approval", "CONDITIONAL", issues=1),
    row("C-006", "published", "HOLD", missing=2),
    row("C-008", "rejected", "HOLD", injection=1),
    row("C-010", "running"),
    row("C-011", "failed"),
]


def aliases(rows):
    return [r["candidate_alias"] for r in rows]


def test_stage_tabs_and_filters():
    assert aliases(filter_dossiers(ROWS, stage="awaiting_approval")) == ["C-001", "C-003"]
    assert aliases(filter_dossiers(ROWS, decision="HOLD")) == ["C-006", "C-008"]
    assert aliases(filter_dossiers(ROWS, flag="issues")) == ["C-003"]
    assert aliases(filter_dossiers(ROWS, flag="missing")) == ["C-006"]
    assert aliases(filter_dossiers(ROWS, flag="injection")) == ["C-008"]
    assert aliases(filter_dossiers(ROWS, stage="awaiting_approval", decision="PASS")) == ["C-001"]
    assert aliases(filter_dossiers(ROWS, q="c-01")) == ["C-010", "C-011"]
    assert aliases(filter_dossiers(ROWS, stage="attention")) == ["C-011"]


def test_unknown_filter_values_mean_all():
    assert len(filter_dossiers(ROWS, stage="nope", flag="nope")) == len(ROWS)


def test_stage_counts():
    counts = stage_counts(ROWS)
    assert counts["all"] == 6 and counts["awaiting_approval"] == 2 and counts["attention"] == 1


def test_home_jobs_and_job_pages():
    settings = Settings(database_url=None, llm_backend="fake", salary_backend="fake",
                        resume_source="fake", card_publisher="fake", drive_inbox_folder_id=None)
    with TestClient(create_app(settings)) as client:
        thread_id = client.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
        wait_until_ready(client, thread_id)

        home = client.get("/", headers=ALICE).text
        assert "승인 대기 1명" in home and f'href="/candidates/{thread_id}"' in home

        jobs = client.get("/jobs", headers=ALICE).text
        assert 'href="/jobs/backend-engineer"' in jobs and "심사 기준 준비 중" in jobs

        job = client.get("/jobs/backend-engineer", headers=ALICE).text
        assert f'href="/candidates/{thread_id}"' in job and "사용 가이드" in job
        assert job.index("사용 가이드") < job.index(f'href="/candidates/{thread_id}"')  # 가이드가 목록 위
        assert "지원 일시" in job and 'class="bar"' not in job  # 상단 바 없음

        dossier = client.get(f"/v1/candidate/{thread_id}/dossier", headers=ALICE).json()
        assert dossier["applied_at"]  # 접수 시각은 API에도
        detail = client.get(f"/candidates/{thread_id}", headers=ALICE).text
        name = assign_names([dossier["candidate_alias"]])[dossier["candidate_alias"]]
        assert name in detail and name in job  # 목록과 상세가 같은 표시 이름
        assert "실무 리드와 HR이 따로 검토하고" not in job  # 바꾼 문구

        filtered = client.get("/jobs/backend-engineer?stage=published", headers=ALICE).text
        assert f'href="/candidates/{thread_id}"' not in filtered and "조건에 맞는 지원자가 없습니다" in filtered

        # 예전 주소는 필터를 유지한 채 공고 화면으로
        old = client.get("/candidates?stage=published", headers=ALICE, follow_redirects=False)
        assert old.headers["location"] == "/jobs/backend-engineer?stage=published"

        assert "심사 기준 준비 중" in client.get("/jobs/frontend-engineer", headers=ALICE).text
        assert client.get("/jobs/nope", headers=ALICE).status_code == 404

        # 다른 사용자에게는 남의 지원자가 보이지 않음
        bob = {"X-User-Id": "bob"}
        assert 'href="/candidates/' not in client.get("/", headers=bob).text
        assert 'href="/candidates/' not in client.get("/jobs/backend-engineer", headers=bob).text


def test_evidence_location_hides_drive_file_id():
    from src.screening.presentation.routers.web import evidence_location

    assert evidence_location("1STXe8pD-SUeXbdxObiRu7_pQAbKJWoCN p.1, 경력") == "이력서 p.1, 경력"
    assert evidence_location("C012_portfolio.pdf p.2") == "C012_portfolio.pdf p.2"  # 파일 이름은 그대로
    assert evidence_location(None) == ""


def test_resume_links_open_drive_in_new_tab(monkeypatch):
    """원본 이력서는 Drive 미리보기 링크로 연다 (서버가 파일을 내려주지 않음). 링크가 없으면 버튼도 없다."""
    from src.screening.infrastructure.mcp.fakes import FakeResumeSource

    settings = Settings(database_url=None, llm_backend="fake", salary_backend="fake",
                        resume_source="fake", card_publisher="fake", drive_inbox_folder_id=None)
    with TestClient(create_app(settings)) as client:
        thread_id = client.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
        wait_until_ready(client, thread_id)
        assert client.get(f"/v1/candidate/{thread_id}/dossier", headers=ALICE).json()["document_links"] == [None]
        assert "Google Drive에서 이력서 열기" not in client.get(f"/candidates/{thread_id}", headers=ALICE).text

        url = "https://drive.google.com/file/d/FILE_ID_1234567890/view"
        monkeypatch.setattr(FakeResumeSource, "view_url", lambda self, ref: url)
        assert client.get(f"/v1/candidate/{thread_id}/dossier", headers=ALICE).json()["document_links"] == [url]
        link = f'href="{url}" target="_blank" rel="noopener noreferrer"'
        detail = client.get(f"/candidates/{thread_id}", headers=ALICE).text
        assert link in detail and "Google Drive에서 이력서 열기" in detail
        assert detail.count(link) == 2  # 상단 버튼 + 지원 정보의 '제출 서류'
        assert link in client.get("/jobs/backend-engineer", headers=ALICE).text  # 목록에서도 바로 열기
