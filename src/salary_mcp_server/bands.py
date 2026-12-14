"""연봉 밴드 규칙. 이 규칙의 주인은 연봉 밴드 서비스(이 패키지)다.

screening은 이 규칙을 모른다. MCP로 물어보고 결과(밴드 레벨, 위치)만 받는다.
그래서 이 모듈은 src.screening의 어떤 것도 import하지 않는다 (서비스 경계).
같은 프로세스에서 이 서비스를 흉내 내는 screening의 fake(infrastructure 어댑터)만 이 모듈을 쓴다.
"""
from dataclasses import dataclass
from pathlib import Path

import yaml

# 위치 값은 MCP 응답의 문자열 그대로 (screening 쪽 SalaryPosition과 값이 같다)
BELOW, WITHIN, ABOVE, UNKNOWN = "below", "within", "above", "unknown"


@dataclass(frozen=True)
class SalaryBand:
    level: str
    years_min: float
    years_max: float
    min: int  # 만원/년
    max: int


def load_bands(role_spec_path: Path) -> list[SalaryBand]:
    """데모 밴드는 직무 YAML의 가상 밴드를 그대로 쓴다."""
    spec = yaml.safe_load(role_spec_path.read_text(encoding="utf-8"))
    return [SalaryBand(**b) for b in spec["salary_bands"]["bands"]]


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


def classify(band: SalaryBand | None, desired_salary: int) -> str:
    """희망 연봉이 밴드 아래·안·위 중 어디인지. 밴드가 없으면 unknown."""
    if band is None:
        return UNKNOWN
    if desired_salary < band.min:
        return BELOW
    if desired_salary > band.max:
        return ABOVE
    return WITHIN
