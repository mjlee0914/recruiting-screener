"""ResumeSourcePort 실제 구현: Google 공식 Drive MCP 서버(Streamable HTTP)에서 PDF 원본을 받는다.

왜 read_file_content(텍스트)가 아니라 download_file_content(원본 바이트)인가:
텍스트로 바뀌면 글자 색·크기가 사라져 흰 글씨 인젝션(C008)을 탐지할 수 없다.
원본을 받아 우리 pdf_parser로 직접 파싱한다.

D8: 이 클래스가 쓰는 도구는 읽기 전용 download_file_content 하나뿐이고, OAuth 범위도 drive.readonly.
받은 바이트는 doc_verify 노드 안에서만 쓰이고 상태·체크포인트에 저장되지 않는다.
"""
import base64
import binascii
import json
from datetime import timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from src.screening.domain.service.ports import ResumeFile
from src.shared.core.exceptions import ResumeSourceError
from src.shared.infra.google_auth import GoogleTokenProvider

DRIVE_MCP_URL = "https://drivemcp.googleapis.com/mcp/v1"
TOOL = "download_file_content"
MAX_BYTES = 10 * 1024 * 1024  # 10MB


class DriveMcpResumeSource:
    def __init__(self, tokens: GoogleTokenProvider, url: str = DRIVE_MCP_URL, timeout_s: float = 30.0):
        self._tokens = tokens
        self._url = url
        self._timeout = timeout_s

    async def fetch(self, file_ref: str) -> ResumeFile:
        try:
            token = await self._tokens.access_token()
            headers = {"Authorization": f"Bearer {token}"}
            async with (
                httpx.AsyncClient(headers=headers, timeout=self._timeout) as http,
                streamable_http_client(self._url, http_client=http) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                result = await session.call_tool(
                    TOOL, {"fileId": file_ref}, read_timeout_seconds=timedelta(seconds=self._timeout)
                )
        except Exception as e:
            raise ResumeSourceError("drive mcp unavailable") from e

        if result.isError:
            raise ResumeSourceError("drive mcp tool error")
        return ResumeFile(file_ref=file_ref, content=decode_pdf(result))


def decode_pdf(result) -> bytes:
    """MCP 결과 → PDF 바이트. structuredContent 또는 텍스트 JSON의 content(base64)를 읽는다."""
    data = result.structuredContent or {}
    if not data:
        for block in result.content:
            if getattr(block, "type", None) == "text":
                try:
                    data = json.loads(block.text)
                except ValueError:
                    data = {}
                break
    data = data.get("result", data)
    if data.get("mimeType") not in (None, "application/pdf"):
        raise ResumeSourceError("not a pdf")
    try:
        content = base64.b64decode(data.get("content", ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ResumeSourceError("bad base64") from e
    if not content.startswith(b"%PDF"):
        raise ResumeSourceError("not a pdf")
    if len(content) > MAX_BYTES:
        raise ResumeSourceError("file too large")
    return content
