"""순수 규칙 (외부 연동 없음, 입력이 같으면 결과도 같음)."""
import hashlib
from dataclasses import dataclass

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


def open_issues(state: dict) -> list[dict]:
    """아직 해결되지 않은 쟁점. 같은 (source, issue_code)가 여러 라운드에 있으면 마지막 라운드 것만."""
    latest: dict[tuple[str, str], dict] = {}
    for c in sorted(state.get("conflict_reasons", []), key=lambda c: c["attempt"]):
        latest[(c["source"], c["issue_code"])] = c
    return [
        c
        for c in latest.values()
        if not c["resolved"] and c["issue_code"] != IssueCode.VERDICT_MISMATCH
    ]
