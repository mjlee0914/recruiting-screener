"""연봉 밴드 비교 MCP 서버 (Streamable HTTP, 과제 요구사항 3번).

실행: uv run python -m src.salary_mcp_server.server   → http://127.0.0.1:8765/mcp
입력은 비교에 필요한 두 값(연차, 희망 연봉)뿐, 출력은 밴드 레벨과 위치뿐 (금액을 되돌려주지 않음).
데모 밴드는 직무 YAML의 가상 밴드를 그대로 쓴다. 요청 값은 로그에 남기지 않는다.
"""
import logging

from mcp.server.fastmcp import FastMCP

from src.screening.domain.policies import classify_salary, find_band
from src.screening.infrastructure.mcp.fakes import load_bands
from src.shared.core.config import get_settings

HOST, PORT = "127.0.0.1", 8765

logging.getLogger("mcp").setLevel(logging.WARNING)  # 요청 본문이 로그에 찍히지 않게
mcp = FastMCP("salary-band", host=HOST, port=PORT, stateless_http=True, json_response=True, log_level="WARNING")
BANDS = load_bands(get_settings().role_spec_path)


@mcp.tool()
def compare_salary_band(years_of_exp: float, desired_salary: int) -> dict:
    """연차에 맞는 연봉 밴드를 찾고 희망 연봉(만원/년)이 밴드 아래·안·위 중 어디인지 돌려준다."""
    band = find_band(BANDS, years_of_exp)
    return {
        "band_level": band.level if band else None,
        "position": classify_salary(band, desired_salary).value,
    }


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
