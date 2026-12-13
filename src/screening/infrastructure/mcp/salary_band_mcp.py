"""SalaryBandPort 실제 구현: Streamable HTTP MCP 서버의 compare_salary_band 도구를 직접 호출 (D13).

LLM 도구 호출이 아니라 노드 코드가 부른다 → 결정적, 희망 연봉이 프롬프트·트레이스로 흐르지 않음.
실패(연결 불가, 타임아웃, 도구 오류)는 모두 SalaryBandError로 바꿔 노드의 폴백 경로로 보낸다.
"""
import json
from datetime import timedelta

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from src.screening.domain.enums import SalaryPosition
from src.screening.domain.service.ports import SalaryComparison
from src.shared.core.exceptions import SalaryBandError

TOOL = "compare_salary_band"


class McpSalaryBand:
    def __init__(self, url: str, timeout_s: float = 10.0):
        self._url = url
        self._timeout = timedelta(seconds=timeout_s)

    async def compare(self, years_of_exp: float, desired_salary: int) -> SalaryComparison:
        try:
            async with (
                streamable_http_client(self._url) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                result = await session.call_tool(
                    TOOL,
                    {"years_of_exp": years_of_exp, "desired_salary": desired_salary},
                    read_timeout_seconds=self._timeout,
                )
        except Exception as e:
            raise SalaryBandError("salary mcp unavailable") from e

        data = _parse(result)
        if result.isError or "position" not in data:
            raise SalaryBandError("salary mcp bad response")
        return SalaryComparison(band_level=data.get("band_level"), position=SalaryPosition(data["position"]))


def _parse(result) -> dict:
    """structuredContent가 있으면 그걸, 없으면 첫 텍스트 블록의 JSON을 읽는다."""
    if result.structuredContent:
        data = result.structuredContent
        return data.get("result", data)  # FastMCP가 dict 반환을 감싸는 경우
    for block in result.content:
        if getattr(block, "type", None) == "text":
            try:
                return json.loads(block.text)
            except ValueError:
                return {}
    return {}
