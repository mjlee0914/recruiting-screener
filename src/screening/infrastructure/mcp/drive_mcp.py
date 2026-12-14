"""ResumeSourcePort 실제 구현: Google 공식 Drive MCP 서버(Streamable HTTP)에서 PDF 원본을 받는다.

왜 read_file_content(텍스트)가 아니라 download_file_content(원본 바이트)인가:
텍스트로 바뀌면 글자 색·크기가 사라져 흰 글씨 인젝션(C008)을 탐지할 수 없다.
원본을 받아 우리 pdf_parser로 직접 파싱한다.

D8: 서류 검증(DriveMcpResumeSource)이 쓰는 도구는 읽기 전용(download_file_content)뿐이다.
받은 바이트는 doc_verify 노드 안에서만 쓰이고 상태·체크포인트에 저장되지 않는다.

DriveMcpInbox: 접수함 폴더를 search_files(parentId)로 훑어 새 이력서를 찾는다 (polling).
화면 업로드만 쓰기 도구(create_file, 실패 정리용 trash_file)를 쓴다.
OAuth 범위: drive.readonly(사람이 직접 올린 파일 읽기) + drive.file(이 앱이 만든 파일에만 쓰기).
"""
import base64
import binascii
import json
import re
from datetime import datetime, timedelta

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from src.screening.domain.service.ports import InboxFile, ResumeFile
from src.shared.core.exceptions import InboxUploadError, PortError, ResumeSourceError
from src.shared.infra.google_auth import GoogleTokenProvider

DRIVE_MCP_URL = "https://drivemcp.googleapis.com/mcp/v1"
PDF_MIME = "application/pdf"
DRIVE_FILE_ID = re.compile(r"[A-Za-z0-9_-]{10,}")
TOOL = "download_file_content"
MAX_BYTES = 10 * 1024 * 1024  # 10MB
MAX_JSON_BYTES = 64 * 1024
FOLDER_ID = re.compile(r"^[A-Za-z0-9_-]{10,100}$")  # 검색식에 끼워 넣으므로 형식 검사 (쿼리 인젝션 방지)
MAX_PAGES = 20


async def call_drive_tool(tokens: GoogleTokenProvider, url: str, timeout_s: float, tool: str, args: dict):
    """Drive MCP 도구 1회 호출. 연결 실패는 ResumeSourceError로 (원문 메시지는 감춤)."""
    try:
        token = await tokens.access_token()
        headers = {"Authorization": f"Bearer {token}"}
        async with (
            httpx.AsyncClient(headers=headers, timeout=timeout_s) as http,
            streamable_http_client(url, http_client=http) as (read, write, _),
            ClientSession(read, write) as session,
        ):
            await session.initialize()
            result = await session.call_tool(tool, args, read_timeout_seconds=timedelta(seconds=timeout_s))
    except Exception as e:
        raise ResumeSourceError("drive mcp unavailable") from e
    if result.isError:
        raise ResumeSourceError("drive mcp tool error")
    return result


class DriveMcpResumeSource:
    def __init__(self, tokens: GoogleTokenProvider, url: str = DRIVE_MCP_URL, timeout_s: float = 30.0):
        self._tokens = tokens
        self._url = url
        self._timeout = timeout_s

    async def fetch(self, file_ref: str) -> ResumeFile:
        result = await call_drive_tool(self._tokens, self._url, self._timeout, TOOL, {"fileId": file_ref})
        return ResumeFile(file_ref=file_ref, content=decode_pdf(result))

    def view_url(self, file_ref: str) -> str | None:
        # Drive 파일 ID 모양일 때만 주소를 만든다 (API로 들어온 임의 문자열이 링크가 되지 않게)
        if not DRIVE_FILE_ID.fullmatch(file_ref or ""):
            return None
        return f"https://drive.google.com/file/d/{file_ref}/view"


def _parse_time(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


class DriveMcpInbox:
    """접수함 폴더 감시용. 폴더 바로 아래 파일만 본다 (하위 폴더 제외)."""

    def __init__(self, tokens: GoogleTokenProvider, folder_id: str, url: str = DRIVE_MCP_URL, timeout_s: float = 30.0):
        if not FOLDER_ID.match(folder_id):
            raise ValueError("DRIVE_INBOX_FOLDER_ID 형식이 올바르지 않습니다")
        self._tokens = tokens
        self._folder = folder_id
        self._url = url
        self._timeout = timeout_s

    async def list_files(self) -> list[InboxFile]:
        files: list[InboxFile] = []
        page_token = None
        for _ in range(MAX_PAGES):
            args = {"query": f"parentId = '{self._folder}'", "excludeContentSnippets": True, "pageSize": 100}
            if page_token:
                args["pageToken"] = page_token
            body = _payload(await call_drive_tool(self._tokens, self._url, self._timeout, "search_files", args))
            for f in body.get("files", []):
                if f.get("trashed") or not f.get("id"):
                    continue
                files.append(InboxFile(file_id=f["id"], title=f.get("title", ""), mime_type=f.get("mimeType", ""),
                                       created_at=_parse_time(f.get("createdTime"))))
            page_token = body.get("nextPageToken")
            if not page_token:
                break
        return files

    async def read_application(self, file_id: str) -> dict:
        result = await call_drive_tool(self._tokens, self._url, self._timeout, TOOL, {"fileId": file_id})
        return decode_json(result)

    async def upload_pdf(self, title: str, content: bytes) -> InboxFile:
        args = {
            "title": title,
            "parentId": self._folder,
            "base64Content": base64.b64encode(content).decode("ascii"),
            "contentMimeType": PDF_MIME,
            "disableConversionToGoogleType": True,  # PDF 그대로 (Google 문서로 바꾸지 않음)
        }
        try:
            body = _payload(await call_drive_tool(self._tokens, self._url, self._timeout, "create_file", args))
        except PortError as e:  # 쓰기 권한(drive.file) 없음도 여기로
            raise InboxUploadError("drive upload failed") from e
        if not body.get("id"):
            raise InboxUploadError("drive upload returned no id")
        return InboxFile(file_id=body["id"], title=body.get("title", title), mime_type=body.get("mimeType", PDF_MIME),
                         created_at=_parse_time(body.get("createdTime")))

    async def trash(self, file_id: str) -> None:
        try:
            await call_drive_tool(self._tokens, self._url, self._timeout, "trash_file", {"fileId": file_id})
        except PortError as e:
            raise InboxUploadError("drive trash failed") from e


def _payload(result) -> dict:
    """MCP 결과 → dict. structuredContent가 없으면 텍스트 블록의 JSON을 읽는다."""
    data = result.structuredContent or {}
    if not data:
        for block in result.content:
            if getattr(block, "type", None) == "text":
                try:
                    data = json.loads(block.text)
                except ValueError:
                    data = {}
                break
    return data.get("result", data) if isinstance(data, dict) else {}


def _content(data: dict) -> bytes:
    try:
        return base64.b64decode(data.get("content", ""), validate=True)
    except (binascii.Error, ValueError) as e:
        raise ResumeSourceError("bad base64") from e


def decode_pdf(result) -> bytes:
    """MCP 결과 → PDF 바이트 (content는 base64)."""
    data = _payload(result)
    if data.get("mimeType") not in (None, "application/pdf"):
        raise ResumeSourceError("not a pdf")
    content = _content(data)
    if not content.startswith(b"%PDF"):
        raise ResumeSourceError("not a pdf")
    if len(content) > MAX_BYTES:
        raise ResumeSourceError("file too large")
    return content


def decode_json(result) -> dict:
    """MCP 결과 → 지원서 JSON(dict)."""
    data = _payload(result)
    content = _content(data)
    if len(content) > MAX_JSON_BYTES:
        raise ResumeSourceError("file too large")
    try:
        parsed = json.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError) as e:
        raise ResumeSourceError("bad json") from e
    if not isinstance(parsed, dict):
        raise ResumeSourceError("bad json")
    return parsed
