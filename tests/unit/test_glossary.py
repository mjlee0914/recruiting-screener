"""화면 용어 안내: 코드 말풍선 + 용어 표. 설명은 YAML·고정 문구에서 (LLM 아님)."""
from fastapi.testclient import TestClient

from src.main import create_app
from src.screening.presentation.glossary import glossary, term
from src.shared.core.config import Settings
from tests.integration.test_api import ALICE, BODY, wait_until_ready


def test_terms_come_from_role_spec_and_fixed_text():
    g = glossary()
    assert g["P5"][0] == "우대 사항" and "10명 이하" in g["P5"][1]
    assert g["L2"][0] == "연봉 밴드" and "4,600~6,000만원" in g["L2"][1]
    assert g["H3"][0] == "HR 확인"
    assert g["INJECTION_SUSPECTED"][0] == "자동 검사"


def test_term_markup_and_escaping():
    html = str(term("R3"))
    assert 'class="term"' in html and 'tabindex="0"' in html and 'role="tooltip"' in html  # 키보드로도 열림
    assert str(term("<script>x</script>")) == "&lt;script&gt;x&lt;/script&gt;"  # 모르는 코드는 이스케이프
    assert str(term(None)) == ""


def test_detail_page_shows_tooltips_and_glossary():
    settings = Settings(database_url=None, llm_backend="fake", salary_backend="fake",
                        resume_source="fake", card_publisher="fake", drive_inbox_folder_id=None)
    with TestClient(create_app(settings)) as client:
        thread_id = client.post("/v1/candidate/screen", json=BODY, headers=ALICE).json()["thread_id"]
        wait_until_ready(client, thread_id)
        page = client.get(f"/candidates/{thread_id}", headers=ALICE).text
    assert 'class="term"' in page  # 면접 질문의 쟁점 코드 등에 말풍선
    assert "용어 안내" in page and "10명 이하 팀에서" in page  # 용어 표 (P5)
