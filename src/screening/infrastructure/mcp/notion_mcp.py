"""CardPublisherPort 실제 구현: Notion 공식 MCP 서버(@notionhq/notion-mcp-server, Streamable HTTP)로 발행.

멱등성 (D11): 페이지의 '멱등 키' 속성에 hash(thread_id + candidate_ref)를 저장하고,
발행 전에 그 키로 데이터 소스를 조회해 이미 있으면 새로 만들지 않는다.
(상태의 notion_url만 믿으면 과거 체크포인트로 포크했을 때 중복 생성될 수 있음)

카드에는 가명·결정·쟁점 코드·검토 요약·면접 질문만 넣는다 (이름·원문·희망 연봉 없음).
도구 이름은 서버 버전마다 접두사가 달라서('API-post-page' 등) 실행 시 목록에서 접미사로 찾는다.
"""
import json
from contextlib import asynccontextmanager

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from src.screening.domain.service.ports import PublishedCard
from src.shared.core.exceptions import CardPublishError

KEY_PROPERTY = "멱등 키"
MAX_TEXT = 1900  # Notion rich_text 한 덩어리 최대 2000자
DECISION_LABELS = {"PASS": "합격", "CONDITIONAL": "조건부 합격", "HOLD": "보류", "REJECT": "불합격", "UNRESOLVED": "미합의"}


def _text(s: str | None) -> list[dict]:
    return [{"type": "text", "text": {"content": (s or "")[:MAX_TEXT]}}]


def _block(kind: str, s: str) -> dict:
    return {"object": "block", "type": kind, kind: {"rich_text": _text(s)}}


def card_properties(key: str, card: dict) -> dict:
    props = {
        "지원자": {"title": _text(card["candidate_alias"])},
        "직무": {"rich_text": _text(card["target_role"])},
        "미해결 쟁점": {"number": len(card["open_issues"])},
        KEY_PROPERTY: {"rich_text": _text(key)},
    }
    if card.get("approved_decision"):
        props["사람 결정"] = {"select": {"name": str(card["approved_decision"])}}
    if card.get("ai_recommendation"):
        props["AI 권고"] = {"select": {"name": str(card["ai_recommendation"])}}
    return props


def card_blocks(card: dict) -> list[dict]:
    ai = DECISION_LABELS.get(str(card.get("ai_recommendation")), "-")
    human = DECISION_LABELS.get(str(card.get("approved_decision")), "-")
    blocks = [
        _block("callout", f"사람 결정: {human} · AI 권고: {ai} — 합성(가상) 지원자 데이터"),
        _block("heading_2", "실무 리드 의견"),
        _block("paragraph", card["tech_summary"]),
        _block("heading_2", "HR 의견"),
        _block("paragraph", card["hr_summary"]),
        _block("heading_2", f"미해결 쟁점 {len(card['open_issues'])}건"),
    ]
    blocks += [_block("bulleted_list_item", f"[{i['issue_code']}] {i['summary']}") for i in card["open_issues"]]
    preferred = card.get("preferred_unconfirmed") or []
    if preferred:  # 쟁점 수와 따로: 우대 사항은 없어도 지원 가능한 항목
        blocks.append(_block("heading_3", f"확인되지 않은 우대 사항 {len(preferred)}건"))
        blocks += [_block("bulleted_list_item", f"[{i['issue_code']}] {i['summary']}") for i in preferred]
    blocks.append(_block("heading_2", "면접 질문"))
    blocks += [
        _block("numbered_list_item", f"{q['question']} (확인할 쟁점: {q['targets_issue']})")
        for q in card["interview_questions"]
    ]
    if card.get("reviewer_comment"):
        blocks += [_block("heading_2", "승인자 코멘트"), _block("paragraph", card["reviewer_comment"])]
    return blocks


def _parse(result) -> dict:
    """MCP 결과 → Notion 응답 dict. Notion API 오류는 isError=false여도 본문에 object='error'로 온다.

    이걸 '결과 없음'으로 읽으면 조회 실패를 '페이지 없음'으로 착각해 중복 생성하므로 반드시 오류로 바꾼다.
    """
    if result.isError:
        raise CardPublishError("notion tool error")
    data = result.structuredContent
    if not data:
        for block in result.content:
            if getattr(block, "type", None) == "text":
                try:
                    data = json.loads(block.text)
                except ValueError:
                    data = None
                break
    if not isinstance(data, dict):
        raise CardPublishError("notion bad response")
    if data.get("object") == "error" or (isinstance(data.get("status"), int) and data["status"] >= 400):
        raise CardPublishError(f"notion api error: {data.get('code', 'unknown')}")
    return data


class NotionMcpCardPublisher:
    def __init__(self, url: str, auth_token: str, database_id: str, data_source_id: str, timeout_s: float = 30.0):
        self._url = url
        self._auth = auth_token
        self._database_id = database_id
        self._data_source_id = data_source_id
        self._timeout = timeout_s

    @asynccontextmanager
    async def _session(self):
        try:
            async with (
                httpx.AsyncClient(headers={"Authorization": f"Bearer {self._auth}"}, timeout=self._timeout) as http,
                streamable_http_client(self._url, http_client=http) as (read, write, _),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                names = [t.name for t in (await session.list_tools()).tools]
                yield session, names
        except CardPublishError:
            raise
        except Exception as e:
            raise CardPublishError("notion mcp unavailable") from e

    @staticmethod
    def _tool(names: list[str], suffix: str) -> str:
        for n in names:
            if n == suffix or n.endswith("-" + suffix):
                return n
        raise CardPublishError(f"notion tool not found: {suffix}")

    async def _find(self, session, names, key: str) -> str | None:
        data = _parse(await session.call_tool(self._tool(names, "query-data-source"), {
            "data_source_id": self._data_source_id,
            "filter": {"property": KEY_PROPERTY, "rich_text": {"equals": key}},
            "page_size": 1,
        }))
        results = data.get("results") or []
        return results[0].get("url") if results else None

    async def find_by_key(self, idempotency_key: str) -> str | None:
        async with self._session() as (session, names):
            return await self._find(session, names, idempotency_key)

    async def publish(self, idempotency_key: str, card: dict) -> PublishedCard:
        async with self._session() as (session, names):
            # 같은 세션 안에서 한 번 더 조회 → 조회와 생성 사이의 틈을 줄인다
            existing = await self._find(session, names, idempotency_key)
            if existing:
                return PublishedCard(url=existing, created=False)
            data = _parse(await session.call_tool(self._tool(names, "post-page"), {
                "parent": {"database_id": self._database_id},
                "properties": card_properties(idempotency_key, card),
                "children": card_blocks(card),
            }))
        url = data.get("url")
        if not url:
            raise CardPublishError("notion page url missing")
        return PublishedCard(url=url, created=True)
