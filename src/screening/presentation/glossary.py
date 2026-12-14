"""화면 용어 안내: 코드(R1, P5, H3, L2, EVIDENCE_MISSING …)에 마우스를 올리면 뜨는 설명.

설명은 LLM이 아니라 직무 정의 YAML과 고정 문구에서 만든다 (화면 문구를 LLM이 만들지 않음, §6).
"""
from functools import lru_cache

import yaml
from markupsafe import Markup, escape

from src.shared.core.config import get_settings

SYSTEM_TERMS = {
    "SALARY_ABOVE_BAND": "희망 연봉이 경력 연수에 맞는 연봉 밴드의 상단을 넘음 (금액은 화면에 표시하지 않음)",
    "SALARY_UNKNOWN": "연봉 밴드 조회 실패 또는 경력 연수를 알 수 없어 처우를 확인하지 못함",
    "EVIDENCE_MISSING": "이력서에서 근거를 찾지 못한 항목이 있음. 추측으로 채우지 않음",
    "INJECTION_SUSPECTED": "흰 글씨·아주 작은 글씨 등 숨은 텍스트 발견. 검토 입력에서 제외함",
    "EXPERIENCE_MISMATCH": "지원서의 경력 연수와 이력서 경력 기간이 맞지 않음",
    "VERDICT_MISMATCH": "실무 리드와 HR의 권고가 서로 다름 (합의 조정 대상)",
    "REVIEW_INCOMPLETE": "AI 호출 실패로 검토 일부가 빠짐. 사람이 직접 확인해야 함",
    "QUOTE_UNVERIFIED": "AI가 단 인용이 문서 글씨에서 확인되지 않아 그 사실을 근거에서 뺌. 원본 확인 권장",
    "text_layer": "글씨 정보가 없는 문서(스캔 이미지)라 내용을 읽지 못함",
    "document_unavailable": "이력서 파일을 불러오지 못함",
    "llm_unavailable": "AI 사실 추출이 실패함",
}


@lru_cache
def glossary() -> dict[str, tuple[str, str]]:
    """코드 → (분류, 설명). 순서는 화면 '용어 안내' 표의 순서."""
    spec = yaml.safe_load(get_settings().role_spec_path.read_text(encoding="utf-8"))
    req = spec.get("requirements", {})
    terms: dict[str, tuple[str, str]] = {}
    for r in req.get("required", []):
        terms[r["id"]] = ("필수 요건", r["text"])
    for p in req.get("preferred", []):
        terms[p["id"]] = ("우대 사항", p["text"])
    for h in spec.get("hr_checks", []):
        terms[h["id"]] = ("HR 확인", h["text"])
    for b in spec.get("salary_bands", {}).get("bands", []):
        terms[b["level"]] = (
            "연봉 밴드",
            f"경력 {b['years_min']}~{b['years_max']}년 구간, {b['min']:,}~{b['max']:,}만원 (가상 밴드)",
        )
    for code, text in SYSTEM_TERMS.items():
        terms[code] = ("자동 검사", text)
    return terms


def term(code) -> Markup:
    """코드를 설명 말풍선이 달린 표시로 바꾼다. 모르는 코드는 그대로(이스케이프) 보여 준다."""
    if code is None:
        return Markup("")
    found = glossary().get(str(code))
    if not found:
        return escape(code)
    kind, text = found
    return Markup(
        '<span class="term" tabindex="0">{code}<span class="tip" role="tooltip">'
        "<strong>{kind}</strong> {text}</span></span>"
    ).format(code=code, kind=kind, text=text)
