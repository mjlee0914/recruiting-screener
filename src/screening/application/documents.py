"""제출 서류(이력서 + 포트폴리오) 표시용 규칙.

resume_files의 첫 파일이 이력서, 나머지가 포트폴리오(추가 서류)다 (접수함이 그 순서로 묶는다).
근거 위치(location)에는 LLM이 파일 참조(Drive 파일 ID 등)를 적으므로, 화면·API에서는
파일 참조 대신 '이력서'·'포트폴리오'로 바꿔 보여 준다. 파일 이름은 상태에 없다 (이름이 들어 있을 수 있음).
"""
from pathlib import PurePosixPath


def document_labels(refs: list[str]) -> list[str]:
    attachments = len(refs) - 1
    labels = ["이력서"] if refs else []
    for i in range(1, len(refs)):
        labels.append("포트폴리오" if attachments == 1 else f"포트폴리오 {i}")
    return labels


def cite(location: str | None, refs: list[str]) -> tuple[str, int | None]:
    """location 속 파일 참조를 서류 이름으로 바꾸고, 몇 번째 서류인지 돌려준다 (모르면 None)."""
    text = location or ""
    labels = document_labels(refs)
    # 긴 참조부터: 'C012.pdf'가 'C012_portfolio.pdf' 안에서 먼저 잡히지 않게
    for i in sorted(range(len(refs)), key=lambda i: -len(refs[i])):
        for token in (refs[i], PurePosixPath(refs[i]).name):
            if token and token in text:
                return text.replace(token, labels[i], 1), i
    return text, None


def label_citations(items: list[dict] | None, refs: list[str]) -> list[dict]:
    """근거 목록 복사본: location을 서류 이름으로 바꾸고 doc(서류 번호, 0=이력서)을 붙인다."""
    out = []
    for item in items or []:
        location, doc = cite(item.get("location"), refs)
        out.append({**item, "location": location, "doc": doc})
    return out


def label_review(review: dict | None, refs: list[str]) -> dict | None:
    if not review:
        return review
    return {**review, "issues": label_citations(review.get("issues"), refs)}
