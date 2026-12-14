"""화면 업로드: 첨부 파일 검사 + 접수함에 올릴 파일 이름 만들기.

- 원래 파일 이름은 서류 종류(포트폴리오·자기소개서 등)를 알아내는 데만 쓰고, Drive에도 화면에도 남기지 않는다.
  실제 이력서 파일 이름에는 지원자 이름이 들어 있곤 하다.
- Drive에 올리는 이름: 'web1a2b3c4d_이력서.pdf', 'web1a2b3c4d_포트폴리오.pdf'.
  같은 무작위 키를 붙여 접수함 poller가 한 지원자의 서류로 정확히 묶게 한다 (inbox_poller.person_key).
- 확장자·Content-Type이 아니라 파일 앞부분(%PDF-)으로 PDF인지 확인한다.
"""
import secrets
from dataclasses import dataclass

from src.screening.application.documents import OTHER_ATTACHMENT, RESUME, document_kind
from src.shared.core.exceptions import InvalidUpload

MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10MB. Drive에서 읽을 때의 한도(drive_mcp.MAX_BYTES)와 같다
MAX_EXTRA_DOCUMENTS = 4  # 이력서 1 + 추가 서류 4 = 심사 요청의 파일 수 한도(5)와 같다
TITLE_WORDS = {OTHER_ATTACHMENT: "첨부"}  # 나머지 종류는 종류 이름 그대로 (이력서·포트폴리오·자기소개서·경력기술서)


@dataclass(frozen=True)
class UploadDocument:
    kind: str  # 이력서 | 포트폴리오 | 자기소개서 | 경력기술서 | 첨부 서류
    content: bytes


def check_pdf(content: bytes) -> None:
    if not content:
        raise InvalidUpload("UPLOAD_EMPTY")
    if len(content) > MAX_UPLOAD_BYTES:
        raise InvalidUpload("UPLOAD_TOO_LARGE")
    if not content.startswith(b"%PDF-"):
        raise InvalidUpload("UPLOAD_NOT_PDF")


def build_documents(resume: bytes, extras: list[tuple[str, bytes]]) -> list[UploadDocument]:
    """extras: (원래 파일 이름, 내용). 첫 문서가 이력서."""
    if len(extras) > MAX_EXTRA_DOCUMENTS:
        raise InvalidUpload("UPLOAD_TOO_MANY")
    docs = [UploadDocument(RESUME, resume)] + [UploadDocument(document_kind(name), data) for name, data in extras]
    for doc in docs:
        check_pdf(doc.content)
    return docs


def new_upload_key() -> str:
    # 'web' + 16진수: 숫자만 있으면 연도·버전 낱말로 보고 지울 수 있어 글자를 앞에 붙인다 (inbox_poller._VERSION)
    return "web" + secrets.token_hex(4)


def upload_titles(docs: list[UploadDocument], key: str) -> list[str]:
    return [f"{key}_{TITLE_WORDS.get(d.kind, d.kind)}.pdf" for d in docs]
