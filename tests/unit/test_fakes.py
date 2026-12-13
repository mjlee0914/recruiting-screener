"""3단계 골격 확인: 연봉 비교 규칙, fake 실패 모드, Notion 멱등 발행."""
import asyncio

import pytest

from src.screening.domain.enums import SalaryPosition
from src.screening.domain.policies import publish_idempotency_key
from src.shared.core.config import Settings
from src.shared.core.exceptions import ResumeSourceError, SalaryBandError
from src.wiring.screening import build_screening_ports


@pytest.fixture
def ports():
    return build_screening_ports(Settings())


# 밴드(L1 0–2년 3800–4600 / L2 2–5년 4600–6000 / L3 5–8년 6000–7600) 기준 분류
@pytest.mark.parametrize(
    ("years", "salary", "level", "position"),
    [
        (4.9, 5400, "L2", SalaryPosition.WITHIN),  # C001
        (4.5, 6800, "L2", SalaryPosition.ABOVE),  # C003 연봉 초과
        (1.2, 3500, "L1", SalaryPosition.BELOW),
        (2.0, 4600, "L2", SalaryPosition.WITHIN),  # 경계값 2년은 위 밴드
        (10.0, 7000, "L3", SalaryPosition.WITHIN),  # 8년 이상도 L3로 비교
    ],
)
def test_salary_comparison(ports, years, salary, level, position):
    result = asyncio.run(ports.salary_band.compare(years, salary))
    assert result.band_level == level
    assert result.position == position


# 결과에 희망 연봉 금액이 들어가지 않는다 (트레이스·상태 PII 방지)
def test_salary_comparison_has_no_amount(ports):
    result = asyncio.run(ports.salary_band.compare(4.5, 6800))
    assert "6800" not in repr(result)


def test_resume_source_reads_pdf_and_blocks_path_escape(ports):
    resume = asyncio.run(ports.resume_source.fetch("resumes/C001.pdf"))
    assert resume.content.startswith(b"%PDF")
    with pytest.raises(ResumeSourceError):
        asyncio.run(ports.resume_source.fetch("../../.env"))


def test_fail_mode_raises_port_error():
    from src.screening.infrastructure.mcp.fakes import FakeSalaryBand

    with pytest.raises(SalaryBandError):
        asyncio.run(FakeSalaryBand(bands=[], fail=True).compare(3, 5000))


# 같은 키로 두 번 발행해도 페이지는 1개만 생긴다
def test_publish_is_idempotent(ports):
    key = publish_idempotency_key("thread-1", "resumes/C001.pdf")
    first = asyncio.run(ports.card_publisher.publish(key, {"decision": "PASS"}))
    second = asyncio.run(ports.card_publisher.publish(key, {"decision": "PASS"}))
    assert first.created is True
    assert second.created is False
    assert first.url == second.url
    assert ports.card_publisher.create_count == 1
