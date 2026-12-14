"""Drive MCP 응답 해석 (네트워크 없이). 실제 연결은 OAuth 로그인 후 수동 확인."""
import base64
import json
from types import SimpleNamespace

import pytest

from src.screening.infrastructure.mcp.drive_mcp import decode_pdf
from src.shared.core.config import Settings
from src.shared.core.exceptions import ResumeSourceError

PDF = (Settings().data_dir / "resumes" / "C001.pdf").read_bytes()


def text_result(payload: dict):
    block = SimpleNamespace(type="text", text=json.dumps(payload))
    return SimpleNamespace(structuredContent=None, content=[block], isError=False)


def test_decodes_base64_pdf_from_text_block():
    payload = {"id": "x", "title": "C001.pdf", "mimeType": "application/pdf",
               "content": base64.b64encode(PDF).decode()}
    assert decode_pdf(text_result(payload)) == PDF


def test_decodes_structured_content():
    result = SimpleNamespace(
        structuredContent={"mimeType": "application/pdf", "content": base64.b64encode(PDF).decode()},
        content=[], isError=False,
    )
    assert decode_pdf(result) == PDF


@pytest.mark.parametrize("payload", [
    {"mimeType": "text/plain", "content": base64.b64encode(b"hello").decode()},  # PDF 아님
    {"mimeType": "application/pdf", "content": base64.b64encode(b"not a pdf").decode()},  # 위장
    {"mimeType": "application/pdf", "content": "%%%not-base64%%%"},
])
def test_rejects_non_pdf(payload):
    with pytest.raises(ResumeSourceError):
        decode_pdf(text_result(payload))


def test_view_url_only_for_drive_file_ids():
    from src.screening.infrastructure.mcp.drive_mcp import DriveMcpResumeSource

    source = DriveMcpResumeSource(tokens=None)
    file_id = "1AbC-def_GhIjKlMnOpQrStUvWxYz"
    assert source.view_url(file_id) == f"https://drive.google.com/file/d/{file_id}/view"
    for bad in ["", "resumes/C001.pdf", "javascript:alert(1)", "../../.env", "a b c d e f g h", "short"]:
        assert source.view_url(bad) is None  # API로 들어온 임의 문자열은 링크로 만들지 않는다
