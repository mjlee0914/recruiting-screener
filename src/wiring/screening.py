"""조립(wiring): 설정을 보고 Port에 어떤 구현체를 꽂을지 정하는 유일한 곳.

그래프·서비스 코드는 ScreeningPorts만 받는다. fake ↔ 실제 전환은 여기 한 곳만 바꾸면 된다.
- 이력서: RESUME_SOURCE=fake(로컬 합성 PDF) | drive(Google Drive MCP)
- Notion: CARD_PUBLISHER=fake | notion (Notion MCP 서버)
- 연봉 밴드: SALARY_BACKEND=fake | mcp
- LLM: LLM_BACKEND=fake | openai
"""
from dataclasses import dataclass
from functools import lru_cache

import yaml

from src.screening.domain.service.ports import (
    CardPublisherPort,
    ResumeInboxPort,
    ResumeSourcePort,
    SalaryBandPort,
)
from src.screening.infrastructure.langgraph.fake_llm import ScriptedLLM, review
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort
from src.screening.infrastructure.mcp.fakes import (
    FakeCardPublisher,
    FakeResumeSource,
    FakeSalaryBand,
    load_bands,
)
from src.shared.core.config import Settings


@dataclass
class ScreeningPorts:
    resume_source: ResumeSourcePort
    salary_band: SalaryBandPort
    card_publisher: CardPublisherPort


@lru_cache
def _read_yaml(path) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def load_role_spec(settings: Settings) -> dict:
    return _read_yaml(settings.role_spec_path)


def build_screening_ports(settings: Settings) -> ScreeningPorts:
    if settings.salary_backend == "mcp":
        from src.screening.infrastructure.mcp.salary_band_mcp import McpSalaryBand

        salary: SalaryBandPort = McpSalaryBand(settings.salary_mcp_url)
    else:
        salary = FakeSalaryBand(load_bands(settings.role_spec_path))

    return ScreeningPorts(
        resume_source=build_resume_source(settings),
        salary_band=salary,
        card_publisher=build_card_publisher(settings),
    )


def build_card_publisher(settings: Settings) -> CardPublisherPort:
    if settings.card_publisher == "notion":
        from src.screening.infrastructure.mcp.notion_mcp import NotionMcpCardPublisher

        if settings.notion_mcp_auth_token is None:
            raise ValueError("CARD_PUBLISHER=notion에는 NOTION_MCP_AUTH_TOKEN이 필요합니다")
        return NotionMcpCardPublisher(
            settings.notion_mcp_url,
            settings.notion_mcp_auth_token.get_secret_value(),
            settings.notion_database_id,
            settings.notion_data_source_id,
        )
    return FakeCardPublisher()


def _google_tokens(settings: Settings):
    from src.shared.infra.google_auth import GoogleTokenProvider

    if not (settings.google_cloud_client_id and settings.google_cloud_client_secret):
        raise ValueError("RESUME_SOURCE=drive에는 GOOGLE_CLOUD_CLIENT_ID/SECRET이 필요합니다")
    return GoogleTokenProvider(
        settings.google_cloud_client_id,
        settings.google_cloud_client_secret.get_secret_value(),
        settings.google_token_path,
    )


def build_resume_source(settings: Settings) -> ResumeSourcePort:
    if settings.resume_source == "drive":
        from src.screening.infrastructure.mcp.drive_mcp import DriveMcpResumeSource

        return DriveMcpResumeSource(_google_tokens(settings))
    return FakeResumeSource(settings.data_dir)


def build_resume_inbox(settings: Settings) -> ResumeInboxPort | None:
    """접수함 폴더 감시. RESUME_SOURCE=drive이고 DRIVE_INBOX_FOLDER_ID가 있을 때만 켠다."""
    if settings.resume_source != "drive" or not settings.drive_inbox_folder_id:
        return None
    from src.screening.infrastructure.mcp.drive_mcp import DriveMcpInbox

    return DriveMcpInbox(_google_tokens(settings), settings.drive_inbox_folder_id)


def build_llm(settings: Settings, role_spec: dict) -> ScreeningLLMPort:
    if settings.llm_backend == "openai":
        from src.screening.infrastructure.llm.openai_llm import OpenAIScreeningLLM

        if settings.openai_api_key is None:
            raise ValueError("LLM_BACKEND=openai에는 OPENAI_API_KEY가 필요합니다")
        return OpenAIScreeningLLM(settings.llm_model, settings.openai_api_key.get_secret_value(), role_spec)
    # 데모용 fake: 두 검토자가 첫 라운드에 PASS로 합의
    return ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
