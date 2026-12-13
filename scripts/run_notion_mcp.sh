#!/usr/bin/env bash
# Notion 공식 MCP 서버를 Streamable HTTP로 띄운다 (http://127.0.0.1:3000/mcp).
# 실행: bash scripts/run_notion_mcp.sh
# .env에서 NOTION_TOKEN(Notion 통합 토큰)과 NOTION_MCP_AUTH_TOKEN(서버 접속용)만 읽는다.
set -euo pipefail
cd "$(dirname "$0")/.."

read_env() { grep -E "^$1=" .env | head -1 | cut -d= -f2-; }
NOTION_TOKEN="$(read_env NOTION_TOKEN)"
AUTH_TOKEN="$(read_env NOTION_MCP_AUTH_TOKEN)"

if [[ -z "$NOTION_TOKEN" ]]; then
  echo ".env의 NOTION_TOKEN이 비어 있습니다. Notion 통합(integration) 토큰(ntn_...)을 넣으세요." >&2
  exit 1
fi

export NOTION_TOKEN AUTH_TOKEN
# 버전 고정: 도구 이름·인자가 버전마다 바뀔 수 있음 (v2: data source API)
exec npx -y @notionhq/notion-mcp-server@2.6.2 --transport http --host 127.0.0.1 --port 3000
