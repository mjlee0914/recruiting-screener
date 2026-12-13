"""근거 위치의 파일 참조 → '이력서'·'포트폴리오' 표시."""
from src.screening.application.documents import (
    cite,
    document_labels,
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


def test_cite_drive_ids_and_file_names():
    assert cite(f"{DRIVE[1]} p.2, 프로젝트", DRIVE) == ("포트폴리오 p.2, 프로젝트", 1)
    assert cite(f"{DRIVE[0]} p.1, 경력", DRIVE) == ("이력서 p.1, 경력", 0)
    # 파일 이름만 적어도 구분, 'C012.pdf'가 'C012_portfolio.pdf' 안에서 잘못 잡히지 않음
    assert cite("C012_portfolio.pdf p.2", LOCAL) == ("포트폴리오 p.2", 1)
    assert cite("C012.pdf p.1", LOCAL) == ("이력서 p.1", 0)
    assert cite("p.1", LOCAL) == ("p.1", None)
    assert cite(None, LOCAL) == ("", None)


def test_label_citations_does_not_mutate_state():
    facts = [{"claim": "x", "evidence_quote": "q", "location": "C012_portfolio.pdf p.2"}]
    out = label_citations(facts, LOCAL)
    assert out[0]["location"] == "포트폴리오 p.2" and out[0]["doc"] == 1
    assert facts[0]["location"] == "C012_portfolio.pdf p.2"  # 원본(상태)은 그대로
    review = {"verdict": "PASS", "issues": [{"issue_code": "R3", "location": "C012.pdf p.1"}]}
    assert label_review(review, LOCAL)["issues"][0]["location"] == "이력서 p.1"
    assert label_review(None, LOCAL) is None
