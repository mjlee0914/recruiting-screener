"""근거 위치의 파일 참조 → '이력서'·'포트폴리오' 표시."""
from src.screening.application.documents import (
    cite,
    document_kind,
    document_labels,
    fact_counts,
    label_citations,
    label_review,
)

DRIVE = ["1STXe8pD-SUeXbdxObiRu7_pQAbKJWoCN", "1AbCdEfGhIjKlMnOpQrStUvWxYz012345"]
LOCAL = ["resumes/C012.pdf", "resumes/C012_portfolio.pdf"]


def test_labels():
    assert document_labels(["a"]) == ["이력서"]
    assert document_labels(["a", "b"]) == ["이력서", "포트폴리오"]
    assert document_labels(["a", "b", "c"]) == ["이력서", "포트폴리오 1", "포트폴리오 2"]
    assert document_labels([]) == []


def test_document_kind_from_file_name():
    assert document_kind("윤재희_포트폴리오.pdf") == "포트폴리오"
    assert document_kind("차유빈_resume_backend_portfolio.pdf") == "포트폴리오"
    assert document_kind("문가람_자기소개서.pdf") == "자기소개서"
    assert document_kind("Kim_cover_letter.pdf") == "자기소개서"
    assert document_kind("문가람_경력기술서.pdf") == "경력기술서"
    assert document_kind("윤재희_github.pdf") == "첨부 서류"  # 종류 낱말이 없으면


def test_labels_use_recorded_kinds_and_number_duplicates():
    assert document_labels(DRIVE, ["이력서", "자기소개서"]) == ["이력서", "자기소개서"]
    refs = ["r", "a", "b", "c"]
    assert document_labels(refs, ["이력서", "포트폴리오", "자기소개서", "포트폴리오"]) == [
        "이력서", "포트폴리오 1", "자기소개서", "포트폴리오 2"]
    # 종류 기록이 없는 예전 심사: 참조 이름으로 추정, 모르면 포트폴리오 (Drive ID)
    assert document_labels(["C012.pdf", "C012_cover.pdf"]) == ["이력서", "자기소개서"]
    assert document_labels(DRIVE) == ["이력서", "포트폴리오"]
    assert document_labels(DRIVE, ["이력서"]) == ["이력서", "포트폴리오"]  # 길이가 안 맞으면 무시
    assert cite(f"{DRIVE[1]} p.1, 지원 동기", DRIVE, ["이력서", "자기소개서"]) == ("자기소개서 p.1, 지원 동기", 1)


def test_fact_counts_per_document():
    facts = [{"doc": 0}, {"doc": 1}, {"doc": 0}, {"doc": None}]
    assert fact_counts(facts, 2) == [2, 1]
    assert fact_counts([], 0) == []


def test_cite_drive_ids_and_file_names():
    assert cite(f"{DRIVE[1]} p.2, 프로젝트", DRIVE) == ("포트폴리오 p.2, 프로젝트", 1)
    assert cite(f"{DRIVE[0]} p.1, 경력", DRIVE) == ("이력서 p.1, 경력", 0)
    # 파일 이름만 적어도 구분, 'C012.pdf'가 'C012_portfolio.pdf' 안에서 잘못 잡히지 않음
    assert cite("C012_portfolio.pdf p.2", LOCAL) == ("포트폴리오 p.2", 1)
    assert cite("C012.pdf p.1", LOCAL) == ("이력서 p.1", 0)
    assert cite("p.1", LOCAL) == ("p.1", None)
    assert cite(None, LOCAL) == ("", None)


def test_cite_location_that_names_two_documents():
    """한 근거가 이력서와 포트폴리오를 함께 인용하면 두 ID 모두 서류 이름으로 바꾼다 (ID가 화면·API에 남지 않게)."""
    text, doc = cite(f"{DRIVE[0]} p.1, 경력사항; {DRIVE[1]} p.1, 강점", DRIVE)
    assert text == "이력서 p.1, 경력사항; 포트폴리오 p.1, 강점"
    assert doc == 0  # 먼저 나온 서류
    assert cite(f"{DRIVE[1]} p.2; {DRIVE[0]} p.1", DRIVE) == ("포트폴리오 p.2; 이력서 p.1", 1)
    assert cite("C012.pdf p.1, C012_portfolio.pdf p.2", LOCAL) == ("이력서 p.1, 포트폴리오 p.2", 0)


def test_label_citations_does_not_mutate_state():
    facts = [{"claim": "x", "evidence_quote": "q", "location": "C012_portfolio.pdf p.2"}]
    out = label_citations(facts, LOCAL)
    assert out[0]["location"] == "포트폴리오 p.2" and out[0]["doc"] == 1
    assert facts[0]["location"] == "C012_portfolio.pdf p.2"  # 원본(상태)은 그대로
    review = {"verdict": "PASS", "issues": [{"issue_code": "R3", "location": "C012.pdf p.1"}]}
    assert label_review(review, LOCAL)["issues"][0]["location"] == "이력서 p.1"
    assert label_review(None, LOCAL) is None
