"""순수 규칙 (외부 연동 없음, 입력이 같으면 결과도 같음)."""
import hashlib
from dataclasses import dataclass
from datetime import date

from src.screening.domain.enums import IssueCode, SalaryPosition

MAX_RECONCILIATION_ATTEMPTS = 2  # 조정 2회 후에도 미합의면 쟁점을 명시하고 종료 (D5)


@dataclass(frozen=True)
class SalaryBand:
    level: str
    years_min: float
    years_max: float
    min: int  # 만원/년
    max: int


def find_band(bands: list[SalaryBand], years_of_exp: float) -> SalaryBand | None:
    """연차에 맞는 밴드. 경계값(예: 2년)은 위 밴드로 본다: years_min <= 연차 < years_max.

    가장 높은 밴드보다 연차가 많으면 가장 높은 밴드로 비교한다 (8년 이상도 L3 기준).
    """
    if not bands:
        return None
    for band in bands:
        if band.years_min <= years_of_exp < band.years_max:
            return band
    top = max(bands, key=lambda b: b.years_max)
    return top if years_of_exp >= top.years_max else None


def classify_salary(band: SalaryBand | None, desired_salary: int) -> SalaryPosition:
    if band is None:
        return SalaryPosition.UNKNOWN
    if desired_salary < band.min:
        return SalaryPosition.BELOW
    if desired_salary > band.max:
        return SalaryPosition.ABOVE
    return SalaryPosition.WITHIN


def publish_idempotency_key(thread_id: str, candidate_ref: str) -> str:
    """같은 스레드·같은 지원자면 몇 번을 재시도해도 같은 키 → Notion 중복 생성 방지 (D11)."""
    return hashlib.sha256(f"{thread_id}:{candidate_ref}".encode()).hexdigest()[:32]


def _unresolved(state: dict) -> list[dict]:
    """아직 해결되지 않은 쟁점. 같은 (source, issue_code)가 여러 라운드에 있으면 마지막 라운드 것만."""
    latest: dict[tuple[str, str], dict] = {}
    for c in sorted(state.get("conflict_reasons", []), key=lambda c: c["attempt"]):
        latest[(c["source"], c["issue_code"])] = c
    return [
        c
        for c in latest.values()
        if not c["resolved"] and c["issue_code"] != IssueCode.VERDICT_MISMATCH
    ]


def open_issues(state: dict) -> list[dict]:
    """미해결 핵심 쟁점: 필수 요건·HR 확인 항목·시스템 쟁점.

    우대 사항은 '없어도 지원 가능'한 항목이라 여기서 뺀다. 섞어 세면 우대 5개가 모두
    미확인일 때 쟁점 수가 부풀려져, 정말 확인해야 할 필수 쟁점이 묻힌다.
    """
    return [c for c in _unresolved(state) if not c.get("preferred")]


def open_preferred(state: dict) -> list[dict]:
    """확인되지 않은 우대 사항 (쟁점 수에는 넣지 않고 따로 보여 준다)."""
    return [c for c in _unresolved(state) if c.get("preferred")]


# ── 이력서 기간 → 총 경력 연수 (지원서 없이 PDF만 올라온 경우, D14 보완 2) ──
def _month_index(ym: str) -> int:
    """'2022.12' → 연*12+월. 형식이 틀리면 ValueError."""
    year, month = ym.strip().replace("-", ".").split(".")[:2]
    y, m = int(year), int(month)
    if not (1900 <= y <= 2100 and 1 <= m <= 12):
        raise ValueError(ym)
    return y * 12 + m


def _months(periods: list[tuple[str, str | None]], today: date) -> set[int]:
    """기간 목록 → 포함된 달의 집합.

    끝난 기간은 시작·끝 달을 모두 센다 (2023.01–2023.12 = 12개월).
    끝이 None(재직 중)이면 이번 달은 아직 안 끝났으므로 빼고 센다 (2022.12–재직 중, 오늘 2026.12 → 48개월).
    """
    now = today.year * 12 + today.month
    months: set[int] = set()
    for start, end in periods:
        s = _month_index(start)
        e = now - 1 if end is None else min(_month_index(end), now)
        months.update(range(s, e + 1))
    return months


def total_years(
    employments: list[tuple[str, str | None]],
    leaves: list[tuple[str, str | None]],
    today: date,
) -> float | None:
    """겹치는 근무 기간은 한 번만 세고, 명시된 휴직 기간은 뺀다. 근무 기간이 없으면 None.

    LLM에게 덧셈을 맡기지 않고 코드로 계산한다 (결정적·테스트 가능).
    """
    if not employments:
        return None
    worked = _months(employments, today) - _months(leaves, today)
    return round(len(worked) / 12, 1)
