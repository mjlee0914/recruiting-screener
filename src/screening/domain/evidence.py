"""근거 인용 검사 (순수 규칙, LLM 없음).

LLM이 단 근거 인용(evidence_quote)이 정말 문서에 있는 글씨인지 코드로 확인한다.
프롬프트로 "인용은 원문 그대로"라고 시켜도 모델은 문장을 지어내거나, 데이터 경로
(예: data.my_review.issues[P3])를 인용 칸에 넣을 수 있다. 화면의 따옴표 안 문장은
사람이 '이력서에 이렇게 적혀 있다'고 믿고 읽으므로, 확인되지 않은 인용은 보여 주지 않는다.

비교 방법: PDF 추출 글씨는 줄바꿈·띄어쓰기·문장부호가 들쭉날쭉하므로 글자·숫자만 남겨 비교한다.
인용 중간의 생략 표시(... 또는 …)·줄바꿈은 조각 경계로 보고, 조각들이 같은 문서 안에 순서대로 있어야 한다.
"""
import re
import unicodedata

_SEPARATORS = re.compile(r"\.{2,}|⋯|\n")  # 생략 표시·줄바꿈. NFKC가 '…'를 '...'로 바꾼 뒤에 나눈다


def normalize(text: str) -> str:
    """글자(L)·숫자(N)·결합 문자(M)만 남긴다. 띄어쓰기·문장부호·기호 차이는 무시."""
    text = unicodedata.normalize("NFKC", text).casefold()
    return "".join(c for c in text if unicodedata.category(c)[0] in "LNM")


def _segments(quote: str) -> list[str]:
    parts = _SEPARATORS.split(unicodedata.normalize("NFKC", quote))
    return [n for p in parts if (n := normalize(p))]


def quote_found(quote: str | None, sources: list[str]) -> bool:
    """quote의 모든 조각이 sources 중 한 곳에 순서대로 있으면 True. 빈 인용은 False."""
    segments = _segments(quote or "")
    if not segments:
        return False
    for source in sources:
        haystack, pos = normalize(source), 0
        for segment in segments:
            found = haystack.find(segment, pos)
            if found < 0:
                break
            pos = found + len(segment)
        else:
            return True
    return False


def quote_from_facts(quote: str | None, fact_quotes: list[str]) -> bool:
    """검토자의 인용: 생략 표시로 나뉜 조각마다 추출된 사실 인용 중 하나에 있으면 True.

    검토자는 이어진 문서가 아니라 사실 인용 목록을 보므로, 서로 다른 사실의 인용을
    '이전 회사 기간…현재 회사 기간'(또는 줄바꿈)처럼 이어 붙일 수 있다. 그래서 조각 사이 순서·같은 출처는 따지지 않는다.
    """
    segments = _segments(quote or "")
    haystacks = [normalize(q) for q in fact_quotes]
    return bool(segments) and all(any(s in h for h in haystacks) for s in segments)


def sources_for(location: str | None, documents: dict[str, str]) -> list[str]:
    """위치에 파일 참조가 적혀 있으면 그 파일만, 없으면 모든 문서에서 찾는다.

    이력서와 포트폴리오를 같이 낸 경우(C012) '포트폴리오에 있는 문장을 이력서 위치로 단 인용'을 잡는다.
    """
    named = [text for ref, text in documents.items() if location and ref in location]
    return named or list(documents.values())
