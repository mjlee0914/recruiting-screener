"""근거 인용 검사 규칙 (순수 함수)."""
from src.screening.domain.evidence import (
    normalize,
    quote_found,
    quote_from_facts,
    sources_for,
)

DOC = "주문 내역 조회 API가 피크 시간 p95 1.8초까지\n느려져 CS 문의가 증가했습니다.\n인덱스 추가 후 p95 0.3초로 줄였습니다."


def test_ignores_spacing_line_breaks_and_punctuation():
    assert quote_found("p95 1.8초까지 느려져", [DOC])  # 원문은 줄바꿈으로 나뉨
    assert quote_found("“주문 내역 조회 API가 피크 시간”", [DOC])  # 따옴표·띄어쓰기 차이
    assert quote_found("ＡＰＩ가", [DOC])  # 전각 문자도 NFKC로 같게 본다
    assert normalize("p95 1.8초!") == "p9518초"


def test_ellipsis_segments_must_appear_in_order():
    assert quote_found("주문 내역 조회 API가 … p95 0.3초로 줄였습니다", [DOC])
    assert quote_found("주문 내역...0.3초로", [DOC])
    assert not quote_found("0.3초로 … 주문 내역", [DOC])  # 순서가 뒤집히면 원문 인용이 아님


def test_rejects_invented_text_and_data_paths():
    assert not quote_found("p95 0.1초로 줄였습니다", [DOC])  # 숫자를 바꾼 인용
    assert not quote_found("data.my_review.issues[P3]; data.other_review.issues는 빈 배열", [DOC])
    assert not quote_found("", [DOC]) and not quote_found(None, [DOC]) and not quote_found("…", [DOC])


def test_segments_must_come_from_the_same_document():
    assert not quote_found("주문 내역 … 포트폴리오 참고", [DOC, "포트폴리오 참고"])


def test_location_with_file_ref_limits_the_search():
    docs = {"resumes/C012.pdf": "이력서 요약", "resumes/C012_portfolio.pdf": "EXPLAIN ANALYZE로 순차 스캔 확인"}
    assert sources_for("resumes/C012_portfolio.pdf p.1, 분석", docs) == [docs["resumes/C012_portfolio.pdf"]]
    assert sources_for("p.1", docs) == list(docs.values())  # 파일이 안 적혀 있으면 전부
    assert sources_for(None, docs) == list(docs.values())
    # 포트폴리오 문장을 이력서 위치로 단 인용은 통과하지 못한다
    assert not quote_found("EXPLAIN ANALYZE로", sources_for("resumes/C012.pdf p.1", docs))


def test_reviewer_may_join_quotes_from_different_facts():
    """실제 LLM 실행(C004)에서 나온 모양: 두 경력 사실의 인용을 …로 이어 붙임."""
    facts = ["코드온 · 주니어 개발자 (2022.03 – 2023.05)", "하늘물류 · 백엔드 개발자 (2023.06 – 재직 중)"]
    assert quote_from_facts("코드온 · 주니어 개발자 (2022.03 – 2023.05)…하늘물류 · 백엔드 개발자 (2023.06 – 재직 중)", facts)
    assert quote_from_facts("코드온 · 주니어 개발자 (2022.03 – 2023.05)\n하늘물류 · 백엔드 개발자 (2023.06 – 재직 중)", facts)
    assert quote_from_facts("백엔드 개발자 (2023.06", facts)
    assert not quote_from_facts("코드온 … 리드 개발자", facts)  # 한 조각이라도 없으면 실패
    assert not quote_from_facts("data.my_review.issues[P3]", facts)
    assert not quote_from_facts(None, facts) and not quote_from_facts("코드온", [])
