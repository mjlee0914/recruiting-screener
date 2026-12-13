"""화면 표시용 한국어 가명 (예: C005 → 윤해솔).

- 화면에서만 쓴다. 상태·체크포인트·LLM 프롬프트·트레이스·Notion에는 기존 가명 코드(candidate_alias)만 간다.
- 이름은 성별 단서가 약한 중성적인 이름만 쓴다 (반사실 CF1: 이름의 성별 단서가 평가에 섞이지 않게).
- 같은 가명 코드는 항상 같은 이름. 접수 순서대로 배정하고 겹치면 다음 이름으로 넘겨,
  먼저 접수한 지원자의 이름이 나중 접수 때문에 바뀌지 않는다.
"""
import hashlib
from collections.abc import Iterable

SURNAMES = ("김", "이", "박", "최", "정", "강", "조", "윤", "장", "임", "한", "오", "서", "신", "권")
GIVEN_NAMES = (
    "하늘", "지우", "유진", "수현", "한결", "다온", "가온", "해솔", "시온", "도담", "이든", "라온",
    "주원", "서진", "은재", "지안", "하람", "이안", "여름", "우주", "마루", "누리", "한별", "바다",
)
NAMES = tuple(s + g for s in SURNAMES for g in GIVEN_NAMES)


def _slot(alias: str) -> int:
    return int.from_bytes(hashlib.sha256(alias.encode()).digest()[:8], "big") % len(NAMES)


def assign_names(aliases_in_order: Iterable[str]) -> dict[str, str]:
    """가명 코드(접수 순서, 오래된 것부터) → 표시 이름. 이름이 다 차면 코드를 그대로 쓴다."""
    names: dict[str, str] = {}
    taken: set[str] = set()
    for alias in aliases_in_order:
        if alias in names:
            continue
        if len(taken) >= len(NAMES):
            names[alias] = alias
            continue
        i = _slot(alias)
        while NAMES[i] in taken:
            i = (i + 1) % len(NAMES)
        names[alias] = NAMES[i]
        taken.add(NAMES[i])
    return names
