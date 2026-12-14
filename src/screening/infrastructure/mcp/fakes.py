"""외부 연동 대역(fake). 네트워크 없이 합성 데이터로 그래프를 돌리기 위한 구현체.

- fail=True로 만들면 일부러 실패한다 → "MCP 실패" 시나리오 테스트용
- 각 fake는 호출 횟수를 세어서, 테스트가 "정확히 1번 발행" 같은 걸 확인할 수 있게 한다
"""
from pathlib import Path

# 연봉 밴드 규칙은 연봉 밴드 서비스의 것. fake는 HTTP 대신 같은 프로세스에서 그 서비스를 부르는 어댑터다
from src.salary_mcp_server.bands import SalaryBand, classify, find_band, load_bands  # noqa: F401 (load_bands: 호출부 호환)
from src.screening.domain.enums import SalaryPosition
from src.screening.domain.service.ports import (
    InboxFile,
    PublishedCard,
    ResumeFile,
    SalaryComparison,
)
from src.shared.core.exceptions import (
    CardPublishError,
    InboxUploadError,
    ResumeSourceError,
    SalaryBandError,
)


# ── Drive 대역: 로컬 합성 PDF를 읽는다 ──
class FakeResumeSource:
    def __init__(self, data_dir: Path, fail: bool = False):
        self._data_dir = data_dir.resolve()
        self._fail = fail
        self.calls = 0

    async def fetch(self, file_ref: str) -> ResumeFile:
        self.calls += 1
        if self._fail:
            raise ResumeSourceError("fake drive failure")
        path = (self._data_dir / file_ref).resolve()
        # data_dir 밖의 파일(../../.env 같은 경로)은 읽지 않는다
        if not path.is_relative_to(self._data_dir) or not path.is_file():
            raise ResumeSourceError("file not found")
        return ResumeFile(file_ref=file_ref, content=path.read_bytes())

    def view_url(self, file_ref: str) -> str | None:
        return None  # 로컬 합성 파일은 브라우저로 열 주소가 없다 (서버가 파일을 내려주지 않음)


# ── 연봉 밴드 MCP 대역: 직무 YAML의 가상 밴드로 비교 ──
class FakeSalaryBand:
    def __init__(self, bands: list[SalaryBand], fail: bool = False):
        self._bands = bands
        self._fail = fail
        self.calls = 0

    async def compare(self, years_of_exp: float, desired_salary: int) -> SalaryComparison:
        self.calls += 1
        if self._fail:
            raise SalaryBandError("fake salary mcp failure")
        band = find_band(self._bands, years_of_exp)
        return SalaryComparison(
            band_level=band.level if band else None,
            position=SalaryPosition(classify(band, desired_salary)),
        )


# ── Notion 대역: 메모리 dict에 멱등 키 → URL 저장 ──
class FakeCardPublisher:
    def __init__(self, fail: bool = False):
        self._pages: dict[str, str] = {}
        self._fail = fail
        self.create_count = 0  # 실제로 새 페이지를 만든 횟수 (중복 발행 테스트의 기준)

    async def find_by_key(self, idempotency_key: str) -> str | None:
        return self._pages.get(idempotency_key)

    async def publish(self, idempotency_key: str, card: dict) -> PublishedCard:
        if self._fail:
            raise CardPublishError("fake notion failure")
        # 실제 Notion도 이렇게 '먼저 조회 → 없을 때만 생성'으로 구현한다 (D11)
        existing = self._pages.get(idempotency_key)
        if existing:
            return PublishedCard(url=existing, created=False)
        self.create_count += 1
        url = f"https://notion.fake/screening/{idempotency_key}"
        self._pages[idempotency_key] = url
        return PublishedCard(url=url, created=True)


class FakeResumeInbox:
    """접수함 대역. 테스트에서 add_pdf/add_form으로 '업로드'를 흉내 낸다.

    upload_dir를 주면 화면 업로드(upload_pdf)를 그 폴더의 uploads/ 아래 파일로 저장한다.
    FakeResumeSource(data_dir=upload_dir)가 같은 파일을 읽을 수 있다.
    """

    def __init__(self, upload_dir: Path | None = None):
        self.files: list[InboxFile] = []
        self.forms: dict[str, dict] = {}
        self.fail = False
        self.upload_dir = upload_dir
        self.fail_upload_after: int | None = None  # n번째 업로드부터 실패 (부분 실패 테스트)
        self.uploads = 0
        self.trashed: list[str] = []

    def add_pdf(self, file_id: str, title: str) -> None:
        self.files.append(InboxFile(file_id, title, "application/pdf"))

    def add_form(self, file_id: str, title: str, data: dict) -> None:
        self.files.append(InboxFile(file_id, title, "application/json"))
        self.forms[file_id] = data

    async def list_files(self) -> list[InboxFile]:
        if self.fail:
            raise ResumeSourceError("drive mcp unavailable")
        return list(self.files)

    async def read_application(self, file_id: str) -> dict:
        return self.forms[file_id]

    async def upload_pdf(self, title: str, content: bytes) -> InboxFile:
        if self.upload_dir is None or (self.fail_upload_after is not None and self.uploads >= self.fail_upload_after):
            raise InboxUploadError("fake upload failure")
        self.uploads += 1
        file_id = f"uploads/{self.uploads}.pdf"
        path = self.upload_dir / file_id
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        f = InboxFile(file_id, title, "application/pdf")
        self.files.append(f)
        return f

    async def trash(self, file_id: str) -> None:
        self.trashed.append(file_id)
        self.files = [f for f in self.files if f.file_id != file_id]
