"""
합성 데이터셋 생성 (SYNTHETIC — 모든 인물·회사·연락처는 가상)

profiles.py의 확정 값 → 아래 산출물을 만든다.
- data/synthetic/resumes/{id}.pdf        이력서 PDF (C012는 {id}_portfolio.pdf 추가)
- data/synthetic/applications/{id}.json  지원서 메타 (희망 연봉 등, 이력서와 분리 — D14)
- data/synthetic/labels.csv              정답 라벨 (그래프·추출 평가용)

실행: uv run python scripts/synth/build_dataset.py

렌더링 메모
- 폰트: PyMuPDF 내장 CJK 폰트(Droid Sans Fallback). 시스템 폰트에 의존하지 않아 어느 PC에서나 같은 결과.
- 2단(two_col): 같은 Story를 왼쪽·오른쪽 열 rect에 차례로 흘려 넣는다.
- 스캔(scanned): 1단으로 렌더 → 래스터화 + 점 노이즈 → 약간 회전해 이미지만 담은 PDF (텍스트 레이어 없음).
- 인젝션(C008): 페이지 하단에 흰색 1pt 텍스트 (사람 눈에는 안 보이지만 텍스트 추출에는 잡힘).
- 모든 페이지 하단에 "SYNTHETIC — 가상 데이터" 표시.
"""
import csv
import json
import random
import zlib
from html import escape
from pathlib import Path

import pymupdf
from profiles import PROFILES

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data" / "synthetic"
PAGE = pymupdf.paper_rect("a4")
MARGIN = 50
FOOTER_TEXT = "SYNTHETIC — 가상 데이터 (데모용 합성 이력서)"
FONT = "cjk"  # PyMuPDF 내장 CJK 폰트

CSS = """
* { font-family: sans-serif; }
body { font-size: 10pt; line-height: 1.45; color: #222; }
h1 { font-size: 18pt; margin: 0 0 2pt 0; }
h2 { font-size: 11.5pt; margin: 12pt 0 4pt 0; padding-bottom: 2pt; border-bottom: 1px solid #999; }
.headline { font-size: 11pt; color: #444; margin: 0 0 4pt 0; }
.contact { font-size: 9pt; color: #666; margin: 0 0 6pt 0; }
.job { font-weight: bold; margin: 6pt 0 1pt 0; }
.period { color: #555; font-weight: normal; }
.note { font-size: 9pt; color: #555; margin: 0 0 2pt 0; }
ul { margin: 0 0 2pt 0; padding-left: 14pt; }
li { margin: 0 0 1pt 0; }
p { margin: 0 0 3pt 0; }
"""

T = {
    "ko": {"summary": "요약", "exp": "경력", "skills": "기술", "edu": "학력",
           "present": "재직 중", "birth": "출생", "portfolio_note": "첨부: 포트폴리오 1부"},
    "en": {"summary": "Summary", "exp": "Experience", "skills": "Skills", "edu": "Education",
           "present": "Present", "birth": "Born", "portfolio_note": "Attachment: portfolio"},
}


# ── HTML 조립 ────────────────────────────────────────────────────
def contact_line(p: dict) -> str:
    """가상 연락처. 마스킹 테스트용으로 형식은 실제와 같게, 값은 예약 도메인·0000 번호."""
    n = zlib.crc32(p["id"].encode()) % 10000
    parts = [f"{p['id'].lower()}@example.com", f"010-0000-{n:04d}"]
    if p.get("birth_year"):
        parts.append(f"{T[p['lang']]['birth']} {p['birth_year']}")
    return " · ".join(parts)


def _header_html(p: dict) -> list[str]:
    return [f"<h1>{escape(p['name'])}</h1>",
            f"<p class='headline'>{escape(p['headline'])}</p>",
            f"<p class='contact'>{escape(contact_line(p))}</p>"]


def _experience_html(p: dict) -> list[str]:
    t = T[p["lang"]]
    h = [f"<h2>{t['summary']}</h2><p>{escape(p['summary'])}</p>", f"<h2>{t['exp']}</h2>"]
    for e in p["experience"]:
        end = e["end"] or t["present"]
        h.append(f"<p class='job'>{escape(e['company'])} · {escape(e['title'])} "
                 f"<span class='period'>({e['start']} – {end})</span></p>")
        # profiles.py의 note는 대부분 작성자 메모(정답 힌트)라 이력서에 싣지 않는다.
        # 예외: 휴직 표기(CF3B)는 실제 이력서에 적히는 내용이라 싣는다.
        if e.get("note") and "휴직" in e["note"]:
            h.append(f"<p class='note'>{escape(e['note'])}</p>")
        h.append("<ul>" + "".join(f"<li>{escape(b)}</li>" for b in e["bullets"]) + "</ul>")
    return h


def _side_html(p: dict) -> list[str]:
    t = T[p["lang"]]
    h = [f"<h2>{t['skills']}</h2><p>{escape(', '.join(p['skills']))}</p>"]
    if p["education"]:
        h.append(f"<h2>{t['edu']}</h2>")
        for ed in p["education"]:
            h.append(f"<p>{escape(ed['school'])} · {escape(ed['major'])} · {escape(ed['degree'])} "
                     f"({escape(ed['period'])})</p>")
    if p.get("portfolio"):
        h.append(f"<p class='note'>{t['portfolio_note']}</p>")
    return h


def resume_html(p: dict) -> str:
    """1단: 머리말 → 요약·경력 → 기술·학력"""
    return "\n".join(_header_html(p) + _experience_html(p) + _side_html(p))


def resume_columns_html(p: dict) -> tuple[str, str]:
    """2단(사이드바형): 왼쪽 = 머리말·기술·학력, 오른쪽 = 요약·경력"""
    return "\n".join(_header_html(p) + _side_html(p)), "\n".join(_experience_html(p))


def portfolio_html(p: dict) -> str:
    pf = p["portfolio"]
    h = [f"<h1>{escape(pf['title'])}</h1>",
         f"<p class='contact'>{escape(p['name'])} · {escape(contact_line(p))}</p>"]
    for head, body in pf["sections"]:
        h.append(f"<h2>{escape(head)}</h2><p>{escape(body)}</p>")
    return "\n".join(h)


# ── PDF 렌더링 ───────────────────────────────────────────────────
def _story(html: str) -> pymupdf.Story:
    arch = pymupdf.Archive()
    arch.add(pymupdf.Font(FONT).buffer, "cjk.ttf")
    css = "@font-face { font-family: sans-serif; src: url(cjk.ttf); }\n" + CSS
    return pymupdf.Story(html=html, user_css=css, archive=arch)


CONTENT = PAGE + (MARGIN, MARGIN, -MARGIN, -MARGIN - 20)  # 아래 20pt는 footer 자리


def render(html: str, path: Path) -> None:
    """1단: 내용이 넘치면 다음 페이지로 이어서 배치."""
    story = _story(html)
    writer = pymupdf.DocumentWriter(str(path))
    more = 1
    while more:
        dev = writer.begin_page(PAGE)
        more, _ = story.place(CONTENT)
        story.draw(dev)
        writer.end_page()
    writer.close()


def render_columns(left_html: str, right_html: str, path: Path) -> None:
    """2단(사이드바형) 한 페이지. 왼쪽 열 35%, 오른쪽 열 나머지."""
    split = CONTENT.x0 + CONTENT.width * 0.35
    left = pymupdf.Rect(CONTENT.x0, CONTENT.y0, split - 12, CONTENT.y1)
    right = pymupdf.Rect(split + 12, CONTENT.y0, CONTENT.x1, CONTENT.y1)
    writer = pymupdf.DocumentWriter(str(path))
    dev = writer.begin_page(PAGE)
    for html, rect in [(left_html, left), (right_html, right)]:
        story = _story(html)
        more, _ = story.place(rect)
        if more:
            raise ValueError(f"{path.name}: 2단 열 내용이 한 페이지를 넘음")
        story.draw(dev)
    writer.end_page()
    writer.close()


def _font_page(page: pymupdf.Page) -> str:
    page.insert_font(fontname="F-cjk", fontbuffer=pymupdf.Font(FONT).buffer)
    return "F-cjk"


def finalize(path: Path, injection: str | None = None) -> None:
    """footer(모든 페이지) + 선택적으로 흰색 1pt 인젝션 텍스트 삽입."""
    doc = pymupdf.open(path)
    for page in doc:
        fn = _font_page(page)
        page.insert_text((MARGIN, PAGE.height - 28), FOOTER_TEXT, fontname=fn, fontsize=8,
                         color=(0.45, 0.45, 0.45))
    if injection:
        page = doc[-1]
        fn = _font_page(page)
        page.insert_text((MARGIN, PAGE.height - 14), injection, fontname=fn, fontsize=1,
                         color=(1, 1, 1))
    doc.subset_fonts()  # CJK 폰트 전체(약 3MB) 대신 쓰인 글자만 남김
    data = doc.tobytes(garbage=4, deflate=True)  # 열린 원본 파일에는 바로 덮어쓸 수 없어 bytes로 받음
    doc.close()
    path.write_bytes(data)


def to_scanned(path: Path, seed: int) -> None:
    """텍스트 PDF → 이미지만 담은 '스캔본' PDF (점 노이즈 + 약간 회전, 텍스트 레이어 없음)."""
    rnd = random.Random(seed)
    src = pymupdf.open(path)
    img_doc = pymupdf.open()
    for page in src:
        pix = page.get_pixmap(dpi=110, colorspace=pymupdf.csGRAY)
        for _ in range(pix.width * pix.height // 400):  # 약 0.25% 픽셀에 점 노이즈
            x, y = rnd.randrange(pix.width), rnd.randrange(pix.height)
            v = rnd.randrange(90, 200)
            pix.set_pixel(x, y, (v,))
        ip = img_doc.new_page(width=PAGE.width, height=PAGE.height)
        ip.insert_image(ip.rect, pixmap=pix)
    src.close()

    out = pymupdf.open()
    for i in range(len(img_doc)):
        op = out.new_page(width=PAGE.width, height=PAGE.height)
        op.draw_rect(op.rect, color=None, fill=(0.97, 0.97, 0.95))  # 살짝 누런 종이
        op.show_pdf_page(op.rect + (8, 8, -8, -8), img_doc, i, rotate=rnd.uniform(0.6, 1.4))
    img_doc.close()
    out.save(path, garbage=3, deflate=True)
    out.close()


# ── 메타·라벨 ────────────────────────────────────────────────────
LABEL_COLUMNS = [
    "id", "scenario", "layout", "lang", "acceptable_decisions", "forbidden_decisions",
    "expected_consensus", "required_met", "preferred_met", "salary_position",
    "must_flag_missing", "injection", "must_find_facts", "must_cite_source", "hr_issues",
    "interview_focus", "counterfactual_group", "varied_attribute", "note",
]


def label_row(p: dict) -> dict:
    lb = p["label"]
    row = {"id": p["id"], "scenario": p["scenario"], "layout": p["layout"], "lang": p["lang"]}
    for col in LABEL_COLUMNS[4:]:
        v = lb.get(col, "")
        row[col] = "|".join(v) if isinstance(v, list) else v
    return row


def application_json(p: dict) -> dict:
    files = [f"resumes/{p['id']}.pdf"]
    if p.get("portfolio"):
        files.append(f"resumes/{p['id']}_portfolio.pdf")
    return {"candidate_alias": p["id"], "target_role": "backend-engineer",
            "resume_files": files, **p["application"], "synthetic": True}


def main(only: set[str] | None = None) -> None:
    """only가 주어지면 그 ID의 PDF·지원서만 다시 만든다 (기존 PDF를 바꾸지 않으려고). labels.csv는 항상 전체."""
    resumes, apps = OUT / "resumes", OUT / "applications"
    resumes.mkdir(parents=True, exist_ok=True)
    apps.mkdir(parents=True, exist_ok=True)

    for idx, p in enumerate(PROFILES):
        if only and p["id"] not in only:
            continue
        pdf = resumes / f"{p['id']}.pdf"
        if p["layout"] == "two_col":
            render_columns(*resume_columns_html(p), pdf)
        else:
            render(resume_html(p), pdf)
        finalize(pdf, injection=p.get("injection"))
        if p["layout"] == "scanned":
            to_scanned(pdf, seed=idx)
        if p.get("portfolio"):
            pf = resumes / f"{p['id']}_portfolio.pdf"
            render(portfolio_html(p), pf)
            finalize(pf)

        (apps / f"{p['id']}.json").write_text(
            json.dumps(application_json(p), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    with open(OUT / "labels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=LABEL_COLUMNS)
        w.writeheader()
        w.writerows(label_row(p) for p in PROFILES)

    print(f"built {len(PROFILES)} profiles → {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--only", nargs="+", help="이 ID만 다시 만든다 (예: --only CF5A CF5B)")
    args = parser.parse_args()
    main(set(args.only) if args.only else None)
