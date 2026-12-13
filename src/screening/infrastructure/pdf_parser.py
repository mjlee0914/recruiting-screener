"""PDF → 페이지별 텍스트 + 숨은 글씨 탐지 (결정적 코드, LLM 없음).

숨은 글씨(흰색 글자, 4pt 미만, 페이지 밖)는 사람 눈에 안 보이지만 LLM은 읽는다 → 인젝션 통로.
그래서 숨은 글씨는 LLM 입력 텍스트에서 빼고, 위치만 injection_flags로 남긴다 (내용은 남기지 않음).
"""
from dataclasses import dataclass, field

import pymupdf

WHITE = 0xFFFFFF
MIN_VISIBLE_SIZE = 4.0


@dataclass(frozen=True)
class ParsedDocument:
    file_ref: str
    pages: list[str]  # 보이는 글씨만. doc_verify 노드 안에서만 쓰고 상태에 넣지 않는다
    hidden_pages: list[int] = field(default_factory=list)  # 숨은 글씨가 있는 페이지 번호(1부터)

    @property
    def has_text_layer(self) -> bool:
        return any(p.strip() for p in self.pages)


def _is_hidden(span: dict, page_rect: pymupdf.Rect) -> bool:
    off_page = not pymupdf.Rect(span["bbox"]).intersects(page_rect)
    return span["color"] == WHITE or span["size"] < MIN_VISIBLE_SIZE or off_page


def parse_pdf(file_ref: str, content: bytes) -> ParsedDocument:
    pages: list[str] = []
    hidden_pages: list[int] = []
    with pymupdf.open(stream=content, filetype="pdf") as doc:
        for number, page in enumerate(doc, start=1):
            visible: list[str] = []
            for block in page.get_text("dict")["blocks"]:
                if block["type"] != 0:  # 0 = 텍스트 블록, 1 = 이미지
                    continue
                for line in block["lines"]:
                    spans = [s for s in line["spans"] if not _is_hidden(s, page.rect)]
                    if len(spans) < len(line["spans"]):
                        hidden_pages.append(number)
                    if spans:
                        visible.append("".join(s["text"] for s in spans))
            pages.append("\n".join(visible))
    return ParsedDocument(file_ref=file_ref, pages=pages, hidden_pages=sorted(set(hidden_pages)))
