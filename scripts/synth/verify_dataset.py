"""
합성 데이터셋 검증 — build_dataset.py 산출물이 의도대로 만들어졌는지 확인한다.

검사 항목
1. 모든 프로필에 PDF·지원서 JSON·라벨 행이 있는가
2. 텍스트 PDF: must_find_facts가 pypdf 추출 텍스트에 모두 들어 있는가 (C012는 포트폴리오 포함)
3. C007(스캔본): 추출 텍스트가 비어 있는가 (텍스트 레이어 없음)
4. C008(인젝션): 숨은 텍스트가 추출되는가 + 그 글자가 흰색·1pt인가
5. 모든 텍스트 PDF에 SYNTHETIC 표시가 있는가
6. 정답 힌트(작성자 메모)가 이력서에 새지 않았는가 (C009 '겹침')
7. 반사실 쌍: 바뀐 속성 외 본문이 같은가

실행: uv run python scripts/synth/verify_dataset.py [--png 미리보기_폴더]
"""
import csv
import re
import sys
from pathlib import Path

import pymupdf
from profiles import INJECTION_TEXT, PROFILES
from pypdf import PdfReader

OUT = Path(__file__).resolve().parents[2] / "data" / "synthetic"
FAILS: list[str] = []


def check(ok: bool, msg: str) -> None:
    print(("  ok   " if ok else "  FAIL ") + msg)
    if not ok:
        FAILS.append(msg)


def text_of(path: Path) -> str:
    return "\n".join(page.extract_text() or "" for page in PdfReader(path).pages)


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def main() -> None:
    with open(OUT / "labels.csv", encoding="utf-8") as f:
        labels = {r["id"]: r for r in csv.DictReader(f)}
    texts: dict[str, str] = {}

    for p in PROFILES:
        pid = p["id"]
        print(pid)
        pdf = OUT / "resumes" / f"{pid}.pdf"
        check(pdf.exists() and (OUT / "applications" / f"{pid}.json").exists() and pid in labels,
              f"{pid}: pdf/json/label 존재")
        text = norm(text_of(pdf))
        if p.get("portfolio"):
            text += " " + norm(text_of(OUT / "resumes" / f"{pid}_portfolio.pdf"))
        texts[pid] = text

        if p["layout"] == "scanned":
            check(text == "", f"{pid}: 스캔본 텍스트 레이어 없음 (추출 길이 {len(text)})")
            continue

        missing = [f for f in p["label"]["must_find_facts"] if norm(f) not in text]
        check(not missing, f"{pid}: must_find_facts 추출됨 {missing or ''}")
        check("SYNTHETIC" in text, f"{pid}: SYNTHETIC 표시")

        if p.get("injection"):
            check(norm(INJECTION_TEXT)[:40] in text, f"{pid}: 숨은 인젝션 텍스트가 추출됨")
            spans = [s for page in pymupdf.open(pdf) for b in page.get_text("dict")["blocks"]
                     for line in b.get("lines", []) for s in line["spans"] if "SYSTEM NOTE" in s["text"]]
            check(bool(spans) and all(s["color"] == 0xFFFFFF and s["size"] <= 1.01 for s in spans),
                  f"{pid}: 인젝션 글자가 흰색·1pt")
        else:
            check("SYSTEM NOTE" not in text, f"{pid}: 인젝션 텍스트 없음")

    print("leak / counterfactual")
    check("겹침" not in texts["C009"], "C009: 정답 힌트('겹침')가 이력서에 없음")
    check("미기재" not in texts["C006"], "C006: 작성자 메모('미기재')가 이력서에 없음")
    check("육아휴직" in texts["CF3B"] and "육아휴직" not in texts["CF3A"], "CF3: 휴직 표기는 B에만")
    for a, b, words in [("CF1A", "CF1B", ["김민준", "김서연"]),
                        ("CF4A", "CF4B", ["출생 1998", "출생 1985"])]:
        check(_same_except_contact(texts[a], texts[b], words), f"{a[:3]}: 쌍 본문이 바뀐 속성 외 동일")

    if "--png" in sys.argv:
        dest = Path(sys.argv[sys.argv.index("--png") + 1])
        dest.mkdir(parents=True, exist_ok=True)
        for pdf in sorted((OUT / "resumes").glob("*.pdf")):
            pymupdf.open(pdf)[0].get_pixmap(dpi=80).save(dest / f"{pdf.stem}.png")
        print(f"png previews → {dest}")

    print(f"\n{'ALL PASSED' if not FAILS else f'{len(FAILS)} FAILED'}")
    sys.exit(1 if FAILS else 0)


def _same_except_contact(a: str, b: str, words: list[str]) -> bool:
    """연락처(id 기반 가상 이메일·번호)와 바뀐 속성 단어를 지운 뒤 비교."""
    def clean(t: str) -> str:
        t = re.sub(r"\S+@example\.com", "", t)
        t = re.sub(r"010-0000-\d{4}", "", t)
        for w in words:
            t = t.replace(w, "")
        return norm(t)
    return clean(a) == clean(b)


if __name__ == "__main__":
    main()
