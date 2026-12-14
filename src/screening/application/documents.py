"""제출 서류(이력서 + 포트폴리오·자기소개서 등) 표시용 규칙.

resume_files의 첫 파일이 이력서, 나머지가 추가 서류다 (접수함이 그 순서로 묶는다).
추가 서류의 종류(포트폴리오·자기소개서·경력기술서)는 접수함이 파일 이름에서 읽어 `document_kinds`로 상태에 남긴다.
파일 이름 자체는 상태에 없다 (이름이 들어 있을 수 있음) — 종류 낱말만 남는다.
근거 위치(location)에는 LLM이 파일 참조(Drive 파일 ID 등)를 적으므로, 화면·API에서는
파일 참조 대신 '이력서'·'포트폴리오'·'자기소개서'로 바꿔 보여 준다.
"""
import re
from pathlib import PurePosixPath

RESUME = "이력서"
LEGACY_ATTACHMENT = "포트폴리오"  # 종류를 모르는 예전 심사의 추가 서류 (예전에는 모두 포트폴리오로 표시)
OTHER_ATTACHMENT = "첨부 서류"  # 파일 이름에 종류 낱말이 없는 추가 서류

# 추가 서류 종류 → 파일 이름 낱말. 위에서부터 먼저 맞는 종류를 쓴다.
KIND_WORDS: dict[str, frozenset[str]] = {
    "포트폴리오": frozenset({"포트폴리오", "portfolio"}),
    "자기소개서": frozenset({"자기소개서", "자소서", "cover", "coverletter"}),
    "경력기술서": frozenset({"경력기술서"}),
}
_SPLIT = re.compile(r"[\s_\-.()\[\]]+")


def document_kind(name: str, default: str = OTHER_ATTACHMENT) -> str:
    """추가 서류의 종류: 'X_포트폴리오.pdf' → 포트폴리오, 'X_cover_letter.pdf' → 자기소개서."""
    tokens = {t.lower() for t in _SPLIT.split(PurePosixPath(name).stem) if t}
    for kind, words in KIND_WORDS.items():
        if tokens & words:
            return kind
    return default


def document_labels(refs: list[str], kinds: list[str] | None = None) -> list[str]:
    """['이력서', '포트폴리오', '자기소개서']. 같은 종류가 여럿이면 '포트폴리오 1', '포트폴리오 2'.

    kinds: 접수함이 남긴 서류 종류(refs와 같은 순서). 없으면 참조 이름으로 추정하고, 그래도 모르면 포트폴리오.
    """
    if not refs:
        return []
    if kinds and len(kinds) == len(refs):
        extra = list(kinds[1:])
    else:
        extra = [document_kind(r, default=LEGACY_ATTACHMENT) for r in refs[1:]]
    totals = {k: extra.count(k) for k in extra}
    seen: dict[str, int] = {}
    labels = [RESUME]
    for k in extra:
        seen[k] = seen.get(k, 0) + 1
        labels.append(k if totals[k] == 1 else f"{k} {seen[k]}")
    return labels


def cite(location: str | None, refs: list[str], kinds: list[str] | None = None) -> tuple[str, int | None]:
    """location 속 파일 참조를 모두 서류 이름으로 바꾸고, 먼저 나온 서류의 번호를 돌려준다 (모르면 None).

    한 근거가 '이력서 p.1; <포트폴리오 ID> p.1'처럼 서류 두 개를 인용할 수 있어서 하나만 바꾸면 안 된다.
    """
    text = location or ""
    labels = document_labels(refs, kinds)
    # 1) 긴 참조부터 자리표시로 바꾼다: 짧은 이름이 긴 이름 안에서 먼저 잡히지 않게
    for i in sorted(range(len(refs)), key=lambda i: -len(refs[i])):
        for token in (refs[i], PurePosixPath(refs[i]).name):
            if token:
                text = text.replace(token, f"\x00{i}\x00")
    # 2) 자리표시가 나온 순서로 첫 서류를 정하고 서류 이름으로 바꾼다
    order = [int(m) for m in re.findall(r"\x00(\d+)\x00", text)]
    text = re.sub(r"\x00(\d+)\x00", lambda m: labels[int(m.group(1))], text)
    return text, (order[0] if order else None)


def label_citations(items: list[dict] | None, refs: list[str], kinds: list[str] | None = None) -> list[dict]:
    """근거 목록 복사본: location을 서류 이름으로 바꾸고 doc(서류 번호, 0=이력서)을 붙인다."""
    out = []
    for item in items or []:
        location, doc = cite(item.get("location"), refs, kinds)
        out.append({**item, "location": location, "doc": doc})
    return out


def label_review(review: dict | None, refs: list[str], kinds: list[str] | None = None) -> dict | None:
    if not review:
        return review
    return {**review, "issues": label_citations(review.get("issues"), refs, kinds)}


def fact_counts(cited_facts: list[dict], n_documents: int) -> list[int]:
    """서류별 근거 사실 수 (documents와 같은 순서). 위치를 알 수 없는 사실은 세지 않는다."""
    counts = [0] * n_documents
    for f in cited_facts:
        if f.get("doc") is not None and f["doc"] < n_documents:
            counts[f["doc"]] += 1
    return counts
