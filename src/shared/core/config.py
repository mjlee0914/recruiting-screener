"""앱 설정. 값은 코드가 아니라 .env / 환경 변수에서 읽는다 (모델 ID 하드코딩 금지)."""
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=REPO_ROOT / ".env", extra="ignore")

    # ── LLM ──
    llm_model: str = ""  # 예: .env의 LLM_MODEL. 비어 있으면 실제 LLM을 못 씀
    openai_api_key: SecretStr | None = None  # SecretStr: print/log 해도 '**********'로 보임

    # ── 대역(fake) ↔ 실제 구현 전환 ──
    llm_backend: Literal["fake", "openai"] = "fake"
    salary_backend: Literal["fake", "mcp"] = "fake"
    resume_source: Literal["fake", "drive"] = "fake"  # drive = Google 공식 Drive MCP
    card_publisher: Literal["fake", "notion"] = "fake"  # notion = Notion 공식 MCP 서버

    # ── 데이터 (합성 데이터 위치, 직무 정의) ──
    data_dir: Path = REPO_ROOT / "data" / "synthetic"
    role_spec_path: Path = REPO_ROOT / "data" / "synthetic" / "role_backend_engineer.yaml"

    # ── 이후 단계에서 쓰는 연결 정보 (지금은 비어 있어도 됨) ──
    database_url: SecretStr | None = None  # 없으면 메모리 체크포인터 (재시작하면 사라짐)
    salary_mcp_url: str = "http://127.0.0.1:8765/mcp"  # 연봉 밴드 Streamable HTTP MCP

    # ── Langfuse (키가 없으면 트레이싱 끔) ──
    langfuse_public_key: str | None = None
    langfuse_secret_key: SecretStr | None = None
    langfuse_host: str = "http://localhost:13000"

    # ── Google Drive (OAuth: scripts/google_oauth_login.py로 최초 로그인) ──
    google_cloud_client_id: str | None = None
    google_cloud_client_secret: SecretStr | None = None
    google_token_path: Path = REPO_ROOT / ".secrets" / "google_token.json"
    drive_files_path: Path = REPO_ROOT / ".secrets" / "drive_files.json"  # 가명 → Drive 파일 ID (데모용)
    # 접수함 polling: 폴더 ID가 있고 RESUME_SOURCE=drive일 때만 켜짐
    drive_inbox_folder_id: str | None = None
    drive_inbox_owner: str = "demo"  # 자동 시작한 심사의 소유자 (화면 로그인 사용자와 같아야 보임)
    drive_poll_interval_s: float = 60.0
    drive_inbox_settle_s: float = 30.0  # 이력서·포트폴리오를 나눠 올려도 함께 읽도록 기다리는 시간

    # ── Notion MCP (직접 띄운 @notionhq/notion-mcp-server --transport http) ──
    notion_mcp_url: str = "http://127.0.0.1:3000/mcp"
    notion_mcp_auth_token: SecretStr | None = None  # MCP 서버 접속용 (Notion 통합 토큰과 다름)
    notion_database_id: str = "4354b24e-9db0-81fd-9400-cc3a091a1ff6"  # '검토 카드' (합성 데이터 데모)
    notion_data_source_id: str = "4354b24e-9db0-81c9-a2df-000baae1a49d"


@lru_cache
def get_settings() -> Settings:
    """앱 전체가 같은 Settings 객체 하나를 쓰게 한다 (매번 .env를 다시 읽지 않음)."""
    return Settings()
