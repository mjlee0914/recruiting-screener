"""Notion MCP 발행기: 멱등 조회 → 없을 때만 생성 (네트워크 없이 가짜 세션으로)."""
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

from src.screening.infrastructure.mcp.notion_mcp import (
    NotionMcpCardPublisher,
    card_blocks,
    card_properties,
)

CARD = {
    "candidate_alias": "C003", "target_role": "backend-engineer",
    "ai_recommendation": "CONDITIONAL", "approved_decision": "CONDITIONAL", "reviewer_comment": None,
    "tech_summary": "필수 요건 충족, R2 운영 근거 확인 필요", "hr_summary": "H1 처우 협의 필요",
    "open_issues": [{"issue_code": "R2", "source": "tech", "summary": "운영 경험 확인"}],
    "interview_questions": [{"question": f"질문 {n}", "targets_issue": "R2"} for n in range(3)],
}


class FakeNotionSession:
    """query-data-source / post-page만 흉내 내는 메모리 Notion."""

    def __init__(self):
        self.pages: list[dict] = []
        self.creates = 0

    async def call_tool(self, name, args):
        if name.endswith("query-data-source"):
            key = args["filter"]["rich_text"]["equals"]
            hits = [p for p in self.pages if p["key"] == key]
            body = {"results": [{"url": p["url"]} for p in hits]}
        else:
            self.creates += 1
            key = args["properties"]["멱등 키"]["rich_text"][0]["text"]["content"]
            page = {"key": key, "url": f"https://notion.so/page-{self.creates}"}
            self.pages.append(page)
            body = {"object": "page", "url": page["url"]}
        block = SimpleNamespace(type="text", text=json.dumps(body))
        return SimpleNamespace(isError=False, structuredContent=None, content=[block])


def make_publisher(session):
    pub = NotionMcpCardPublisher("http://x/mcp", "t", "db", "ds")

    @asynccontextmanager
    async def fake_session():
        yield session, ["API-query-data-source", "API-post-page", "API-get-self"]

    pub._session = fake_session
    return pub


async def test_publish_twice_creates_one_page():
    session = FakeNotionSession()
    pub = make_publisher(session)
    first = await pub.publish("key-1", CARD)
    second = await pub.publish("key-1", CARD)
    assert first.created and not second.created
    assert first.url == second.url
    assert session.creates == 1
    assert await pub.find_by_key("key-1") == first.url
    assert await pub.find_by_key("other") is None


def test_card_has_no_pii_fields_and_three_questions():
    text = json.dumps([card_properties("k", CARD), card_blocks(CARD)], ensure_ascii=False)
    assert "desired_salary" not in text
    assert text.count("numbered_list_item") >= 3
    assert card_properties("k", CARD)["사람 결정"] == {"select": {"name": "CONDITIONAL"}}


def test_preferred_items_are_listed_apart_from_open_issues():
    card = {**CARD, "preferred_unconfirmed": [{"issue_code": "P2", "summary": "Docker 경험 미확인"}]}
    props, texts = card_properties("k", card), [
        b[b["type"]]["rich_text"][0]["text"]["content"] for b in card_blocks(card)
    ]

    assert props["미해결 쟁점"]["number"] == 1  # 우대 사항은 세지 않는다
    assert "미해결 쟁점 1건" in texts
    assert "확인되지 않은 우대 사항 1건" in texts
    assert "[P2] Docker 경험 미확인" in texts


async def test_notion_error_body_is_not_treated_as_not_found():
    """404 오류 본문을 '페이지 없음'으로 읽으면 중복 생성된다 → 반드시 예외."""
    import pytest

    from src.shared.core.exceptions import CardPublishError

    class ErrorSession(FakeNotionSession):
        async def call_tool(self, name, args):
            body = {"status": 404, "object": "error", "code": "object_not_found"}
            return SimpleNamespace(isError=False, structuredContent=None,
                                   content=[SimpleNamespace(type="text", text=json.dumps(body))])

    session = ErrorSession()
    with pytest.raises(CardPublishError):
        await make_publisher(session).publish("key-1", CARD)
    assert session.creates == 0
