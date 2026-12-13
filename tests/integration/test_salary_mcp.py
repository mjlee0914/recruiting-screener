"""연봉 밴드 Streamable HTTP MCP 서버 ↔ 클라이언트 (§9 'MCP 실패' 포함).

서버를 하위 프로세스로 띄워 실제 HTTP로 호출한다 (8765 포트가 이미 쓰이면 그 서버를 사용).
"""
import socket
import subprocess
import sys
import time

import pytest

from src.screening.domain.enums import SalaryPosition
from src.screening.infrastructure.mcp.salary_band_mcp import McpSalaryBand
from src.shared.core.exceptions import SalaryBandError

URL = "http://127.0.0.1:8765/mcp"


def _port_open(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture(scope="module")
def salary_server():
    proc = None
    if not _port_open(8765):
        proc = subprocess.Popen(
            [sys.executable, "-m", "src.salary_mcp_server.server"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        for _ in range(50):
            if _port_open(8765):
                break
            time.sleep(0.2)
    yield URL
    if proc:
        proc.terminate()
        proc.wait(timeout=5)


async def test_compare_over_http(salary_server):
    client = McpSalaryBand(salary_server)
    above = await client.compare(4.5, 6800)
    within = await client.compare(4.9, 5400)
    assert (above.band_level, above.position) == ("L2", SalaryPosition.ABOVE)
    assert within.position == SalaryPosition.WITHIN


async def test_server_down_raises_port_error():
    with pytest.raises(SalaryBandError):
        await McpSalaryBand("http://127.0.0.1:8799/mcp", timeout_s=2).compare(3, 5000)
