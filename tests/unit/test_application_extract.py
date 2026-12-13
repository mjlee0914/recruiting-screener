"""지원서 JSON 없이 이력서 PDF만 올라온 경우 (D14 보완 2).

- 경력 연수는 LLM이 아니라 코드(total_years)가 계산: 겹침 1번만, 휴직 제외
- 스캔본은 LLM 없이 '확인 불가'
- 추출 결과로 심사하면 H2(지원서 vs 이력서 경력)는 쟁점에서 빠짐
- 경력 연수를 모르면 연봉 MCP를 부르지 않음
"""
import asyncio
from datetime import date

import pytest

from src.screening.domain.enums import SalaryPosition
from src.screening.domain.policies import total_years
from src.screening.infrastructure.application_extractor import LlmApplicationExtractor
from src.screening.infrastructure.langgraph.fake_llm import ScriptedLLM, review
from src.screening.infrastructure.langgraph.schemas import ApplicationExtractOut, Period
from src.screening.infrastructure.mcp.fakes import FakeResumeSource
from tests.graph.test_screening_scenarios import SETTINGS, codes, run, start_state

TODAY = date(2026, 12, 13)


# ── 경력 연수 계산 ──
@pytest.mark.parametrize(("employments", "leaves", "expected"), [
    ([("2023.01", "2023.12")], [], 1.0),  # 끝난 기간: 시작·끝 달 포함
    ([("2022.12", None)], [], 4.0),  # 재직 중: 이번 달은 아직 안 끝남
    ([("2022.12", None)], [("2024.03", "2025.02")], 3.0),  # CF3B: 휴직 1년 제외 → 지원서 3.0과 일치
    ([("2020.01", "2021.12"), ("2021.07", "2022.06")], [], 2.5),  # 겹친 6개월은 한 번만
    ([], [], None),  # 근무 기간 없음 → 추측하지 않음
])
def test_total_years(employments, leaves, expected):
    assert total_years(employments, leaves, TODAY) == expected


def test_total_years_rejects_bad_dates():
    with pytest.raises(ValueError):
        total_years([("2023.13", None)], [], TODAY)


# ── 추출기 ──
def extractor(app: ApplicationExtractOut | None = None):
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    if app is not None:
        llm.application = app
    return LlmApplicationExtractor(FakeResumeSource(SETTINGS.data_dir), llm, today=TODAY), llm


def test_extract_years_from_periods():
    ex, llm = extractor(ApplicationExtractOut(
        employments=[Period(start="2022.12")], leaves=[Period(start="2024.03", end="2025.02")],
    ))
    app = asyncio.run(ex.extract("resumes/CF3B.pdf"))
    assert app.declared_years_of_exp == 3.0
    assert app.desired_salary is None and app.available_in_weeks is None  # 이력서에 없으면 None
    assert llm.calls["extract_application"] == 1


def test_scanned_pdf_is_not_guessed():
    ex, llm = extractor()
    app = asyncio.run(ex.extract("resumes/C007.pdf"))
    assert app.declared_years_of_exp is None
    assert llm.calls["extract_application"] == 0  # 글씨가 없으면 LLM을 부르지 않는다


@pytest.mark.parametrize("bad", [
    ApplicationExtractOut(employments=[Period(start="작년")]),  # 날짜 형식 위반 → None
    ApplicationExtractOut(employments=[], desired_salary=-5, available_in_weeks=99),  # 범위 밖 → None
])
def test_bad_llm_output_becomes_unknown(bad):
    ex, _ = extractor(bad)
    app = asyncio.run(ex.extract("resumes/C001.pdf"))
    assert app.declared_years_of_exp is None
    assert app.desired_salary is None and app.available_in_weeks is None


# ── 그래프: H2 제외, 연차 없음 처리 ──
def resume_state(alias: str, years):
    return {**start_state(alias, years), "application_source": "resume"}


def test_h2_is_dropped_when_application_comes_from_resume():
    llm = lambda: ScriptedLLM(tech=[review("PASS")], hr=[review("CONDITIONAL", "H2", "H3")])
    with_form, _, _ = asyncio.run(run(llm(), {**start_state("C001", 4.9), "application_source": "form"}, 5400))
    from_resume, _, _ = asyncio.run(run(llm(), resume_state("C001", 4.9), 5400))
    assert "H2" in codes(with_form)
    assert "H2" not in codes(from_resume) and "H3" in codes(from_resume)  # H2만 빠지고 나머지는 그대로 (입사 시점은 적혀 있음)


def test_h3_is_dropped_when_start_date_not_provided():
    llm = lambda: ScriptedLLM(tech=[review("PASS")], hr=[review("CONDITIONAL", "H3")])
    given, _, _ = asyncio.run(run(llm(), start_state("C001", 4.9, weeks=12), 5400))
    missing, _, _ = asyncio.run(run(llm(), {**start_state("C001", 4.9), "available_in_weeks": None}, 5400))
    assert "H3" in codes(given)  # 적었는데 일정과 안 맞으면 쟁점
    assert "H3" not in codes(missing)  # 안 적었으면 처우 협의 단계에서 확인


def test_unknown_years_skips_salary_mcp():
    state, _, salary = asyncio.run(run(ScriptedLLM(tech=[review("HOLD")], hr=[review("HOLD")]),
                                       resume_state("C001", None), 5400))
    assert salary.calls == 0
    assert state["salary_check"]["position"] == SalaryPosition.UNKNOWN


def test_unknown_years_without_salary_is_not_provided():
    state, _, salary = asyncio.run(run(ScriptedLLM(tech=[review("HOLD")], hr=[review("HOLD")]),
                                       resume_state("C001", None), None))
    assert salary.calls == 0
    assert state["salary_check"]["position"] == SalaryPosition.NOT_PROVIDED
