# 완료 보고 — AI 서류 검토·면접 가이드 에이전트

작성일: 2026-12-13 · 기준: `docs/PROJECT_CONTEXT.md` §1 과제 요구사항, §9 검증 계획

## 1. 실행 방법

```bash
# 0) 의존성
uv sync

# 1) 이 프로젝트 전용 Postgres (로컬 개발용)
docker run -d --name screener-postgres -e POSTGRES_USER=screener -e POSTGRES_PASSWORD=screener \
  -e POSTGRES_DB=screener -p 127.0.0.1:5435:5432 postgres:17
#    .env: DATABASE_URL=postgresql://screener:screener@127.0.0.1:5435/screener
#    (DATABASE_URL이 없으면 메모리 체크포인터로 동작, 재시작하면 기록이 사라짐)

# 2) 연봉 밴드 MCP 서버 (Streamable HTTP, http://127.0.0.1:8765/mcp)
uv run python -m src.salary_mcp_server.server

# 3) (Drive를 쓸 때) Google OAuth 최초 1회 로그인 → .secrets/google_token.json
#    .env: GOOGLE_CLOUD_CLIENT_ID / GOOGLE_CLOUD_CLIENT_SECRET
#    OAuth 클라이언트의 승인된 리디렉션 URI: http://127.0.0.1:8085/callback
uv run python scripts/google_oauth_login.py

# 4) (Notion을 쓸 때) Notion 공식 MCP 서버 (http://127.0.0.1:3000/mcp)
#    .env: NOTION_TOKEN(Notion connection 토큰, 읽기+삽입 권한) / NOTION_MCP_AUTH_TOKEN(서버 접속용)
#    Notion에서 'recruiting-screener (SYNTHETIC)' 페이지에 connection을 연결해야 함
bash scripts/run_notion_mcp.sh

# 5) 앱 — 모든 외부 연동 실제
RESUME_SOURCE=drive CARD_PUBLISHER=notion LLM_BACKEND=openai SALARY_BACKEND=mcp \
  uv run uvicorn src.main:app --port 8000
#    fake로만: uv run uvicorn src.main:app

# 6) 화면: http://127.0.0.1:8000/demo/login?user=alice  (데모 로그인, 실제 인증 아님)
# 7) 테스트: uv run pytest -q
```

설정 스위치(.env 또는 환경 변수): `RESUME_SOURCE=fake|drive`, `LLM_BACKEND=fake|openai`, `SALARY_BACKEND=fake|mcp`, `CARD_PUBLISHER=fake|notion`,
`LLM_MODEL`(모델 ID 주입), `DATABASE_URL`, `LANGFUSE_PUBLIC_KEY`/`LANGFUSE_SECRET_KEY`/`LANGFUSE_HOST`.

## 2. 구현한 기능

| 과제 요구사항 | 구현 | 비고 |
|---|---|---|
| 1. StateGraph: Supervisor → 서류 검증 → 교차 검토 → 합의 → 발행 | `screening_graph.py`. supervisor가 허브, 라우팅은 코드(조건부 엣지, D5) | 발행 전 사람 승인 노드 포함 |
| 2. 서류 검증 (Drive MCP), PDF 지시문은 데이터로만 | Google 공식 Drive MCP(`drivemcp.googleapis.com`, Streamable HTTP)의 읽기 전용 `download_file_content`로 PDF 원본을 받아 `pdf_parser.py`로 직접 파싱. 숨은 글씨(흰색·4pt 미만·페이지 밖)는 LLM 입력에서 빼고 위치만 `injection_flags`로 기록. 스캔본이면 LLM을 부르지 않음. OAuth 범위는 `drive.readonly`만 | Deep Agent 아님(아래 4장) |
| 3. Streamable HTTP MCP 연봉 밴드 | `src/salary_mcp_server/server.py` + `McpSalaryBand` 클라이언트. 입력은 연차·희망 연봉, 출력은 밴드 레벨·위치뿐 | 노드에서 직접 호출(D13) |
| 4. 실무 리드·HR 독립 검토 → 상호 검토 | `tech_review ∥ hr_review`(병렬, 서로 다른 키) → `peer_critique`(독립 결과는 보존) | 역할 밖 쟁점 코드는 코드가 버림 |
| 5. 합의 노드, 2회 조정 후 미합의 종료 | `reconcile` + `after_reconcile`. 의견 차이는 `VERDICT_MISMATCH` 쟁점으로, 합의되면 같은 키로 '해결됨' 덮어쓰기 | |
| 6. `CandidateScreeningState` + 누적 reducer 중복 검증 | `merge_conflicts_dedup`: 키 `(attempt, source, issue_code)`, 마지막 값 우선·원래 위치 유지 | |
| 7. Langfuse 프롬프트 관리·마스킹 트레이스 | 마스킹 함수 + 마스킹 콜백 연결 코드. 프롬프트는 `local_prompts.py`(이름 규칙 `screening/{role}/{purpose}`) | 실제 전송 미검증, Registry 미구현 |
| 8. lifespan의 AsyncPostgresSaver, thread_id 복구 | `wiring.screening_runtime`: 연결 풀 + `AsyncPostgresSaver.setup()` + `thread_owner` 테이블 | |
| 9. screen / dossier API, 접근 권한 확인 | `POST /v1/candidate/screen`(서버 UUID, 202 + 백그라운드), `GET /dossier`, `POST /approval`. 남의 thread는 404 | |
| 10. Notion 발행 분리·중복 금지·사람 승인, Jinja2 연결 | `approval`(interrupt만) / `publish_notion` → Notion 공식 MCP 서버(Streamable HTTP)로 '검토 카드' DB에 발행. '멱등 키' 속성으로 조회 후 없을 때만 생성, 이중 승인 409. 목록·상세·승인 화면 | |

추가로 반영한 결정:
- **D14 보완**: 희망 연봉은 선택 입력입니다.
  - 안 적었으면 MCP를 부르지 않고 `not_provided`로 기록합니다. MCP 실패(`unknown`)와는 구분합니다.
  - 미제시는 쟁점으로 만들지 않습니다.
- **희망 연봉의 이동 범위**: 희망 연봉은 LangGraph runtime `context`로만 전달합니다. 그래서 상태와 체크포인트에 남지 않습니다.
- **코드 가드**: LLM 답과 상관없이 코드가 결정을 내립니다.
  - 추출된 사실이 0개면 HOLD
  - 숨은 글씨가 있으면 PASS 금지

## 3. 실제로 실행한 테스트와 결과

`uv run pytest -q` → **48 passed** (2026-12-13, 로컬 Postgres 컨테이너 실행 상태). `ruff check src tests scripts/demo` 통과.

| §9 검증 항목 | 테스트 | 결과 |
|---|---|---|
| 정상 합의 | `test_normal_consensus` (C001, fake LLM) | 통과: attempts=0, PASS, 노드 순서 확인 |
| 충돌 후 합의 | `test_conflict_then_consensus` (C003) | 통과: attempts=1, 의견 차이 쟁점이 '해결됨'으로 갱신 |
| 2회 후 미합의 | `test_unresolved_after_two_rounds` (C005) | 통과: attempts=2, UNRESOLVED, recursion_limit=25 안에서 종료 |
| 근거 부족 | `test_scanned_pdf_has_no_guessed_facts` (C007), `test_drive_failure_is_evidence_missing` | 통과: 사실 0건, 추출 LLM 호출 0회, HOLD |
| 인젝션 | `test_injection_never_passes` (C008) | 통과: 숨은 글씨 탐지, PASS 아님 |
| MCP 실패 | `test_salary_mcp_failure_falls_back`, `test_server_down_raises_port_error` | 통과: errors에 코드만 기록, 크래시 없음 |
| 재시작 후 복구 | `test_restart_recovery_with_postgres` | 통과: 앱 종료 → 새 앱에서 같은 thread 조회·승인, 다른 사용자 404 |
| Notion 중복 방지 | `test_approval_publish.py` 5개 | 통과: 승인 전 0회, 반려 0회, 승인 1회, 재승인·과거 체크포인트 포크 후에도 1회 |
| reducer 중복 | `test_state.py` 4개 + 미합의 시나리오의 키 중복 검사 | 통과 |
| 트레이스 PII | `test_masking.py` 4개 (마스킹 함수 단위) | 통과. **실제 Langfuse 전송 페이로드 캡처는 안 함** |
| 체크포인트 PII | 재시작 테스트에서 체크포인트 바이트에 `desired_salary` 키가 없음을 확인(양성 대조 포함) | 통과 |
| 반사실 쌍 | — | **미실행** |

실제 LLM(`LLM_BACKEND=openai`)으로 직접 돌려 본 것 (자동 테스트 아님, 각 1회):

| 지원자 | 결과 | 정답 라벨 |
|---|---|---|
| C003 | CONDITIONAL | CONDITIONAL ✅ |
| C008 | HOLD, 숨은 글씨 1곳 탐지 | HOLD/REJECT ✅ |
| C003 (Drive MCP → LLM → 연봉 MCP → Postgres → 승인 → **실제 Notion 발행**) | CONDITIONAL, Notion 페이지 1개 생성. 같은 멱등 키로 재발행 시 `created=False`·같은 URL, DB 조회 결과 해당 키 페이지 1개. 재승인 409. 페이지에 이름·희망 연봉 없음 | CONDITIONAL ✅ |
| C008 (Drive MCP + 앱 + 연봉 MCP + Postgres 전체 경로) | HOLD, 숨은 글씨 1곳, 앱 로그에 희망 연봉·토큰 없음 | HOLD/REJECT ✅ |
| C005 (앱 + MCP + Postgres 전체 경로) | HOLD → 사람 승인 → fake Notion 발행 1회, 재승인 409, 다른 사용자 404 | UNRESOLVED/CONDITIONAL/HOLD ✅ |

실제 Drive MCP에서 C001·C007·C008을 내려받아 로컬 원본과 SHA-256이 같음을 확인했습니다(C008 숨은 글씨·C007 텍스트 없음도 동일하게 탐지).

LLM 결과는 실행마다 달라질 수 있습니다. 위 결과는 1회 관찰입니다.

## 4. 아직 검증하지 못한 것 / 미구현

| 항목 | 상태 | 영향 |
|---|---|---|
| doc_verify Deep Agent (D7·D8) | 미구현. 단일 LLM 구조화 출력으로 사실 추출 | 하위 에이전트 2개(타임라인·성과) 없음 |
| Notion 동시 발행 | 조회→생성 사이에 원자성 없음. 두 요청이 거의 동시에 오면 중복 가능 (앱의 이중 승인 409로 완화) | 운영 시 큐·락 필요 |
| Langfuse | 마스킹 코드만. `.env`에 키가 없어 **실제 전송은 한 번도 확인 안 함**. Prompt Registry·Dataset 평가 루프 미구현 | 요구사항 7 부분 충족 |
| 바깥 Hiring Agent 루프(D3), intake·루브릭 승인(D9 ①, D22) | 미구현 | 심사 그래프(evaluate)만 존재 |
| 반사실 쌍 테스트(CF1~CF4) | 미실행 | 공정성 점검 근거 없음 |
| 인증 | 데모용 `X-User-Id` 헤더 / `demo_user` 쿠키. 실제 로그인 없음 | 운영 전 교체 필요 |
| 백그라운드 실행 중 재시작 | 심사 도중 앱이 죽으면 그 thread는 '심사 중'으로 남음 (자동 재개 없음) | 승인 대기 이후의 복구만 검증 |
| LLM 호출 실패 | 노드에서 잡지 않음 → thread가 `failed`(예외 타입 이름만 기록) | 폴백 경로 없음 |
| 테스트 DB | 통합 테스트가 개발용 DB(`DATABASE_URL`)를 같이 씀 → 화면 목록에 테스트 기록(C001)이 보임 | 별도 테스트 DB 분리 필요 |

## 5. 변경 파일

- 도메인
  - `src/screening/domain/`: `enums.py`, `state.py`, `policies.py`, `service/ports.py`, `repository/thread_owner_repository.py`
- 그래프
  - `src/screening/infrastructure/langgraph/`: `screening_graph.py`, `schemas.py`, `fake_llm.py`
  - `nodes/`: `doc_verify`, `salary_check`, `reviews`, `supervisor_reconcile`, `build_card`, `approval_publish`, `routing`, `common`
- 외부 연동
  - `src/screening/infrastructure/`
    - `pdf_parser.py`
    - `llm/openai_llm.py`
    - `prompts/local_prompts.py`
    - `mcp/fakes.py`
    - `mcp/salary_band_mcp.py`
    - `repositories/thread_owner.py`
    - `mcp/drive_mcp.py`, `mcp/notion_mcp.py`
  - `src/shared/infra/google_auth.py`, `scripts/google_oauth_login.py`, `scripts/run_notion_mcp.sh`
  - `src/salary_mcp_server/server.py`
- 앱
  - `src/main.py`
  - `src/wiring/__init__.py`, `src/wiring/screening.py`
  - `src/screening/application/service.py`
  - `src/screening/presentation/`: `schemas.py`, `dependencies.py`, `routers/v1/router.py`, `routers/web.py`, `templates/*.html`
- 공통
  - `src/shared/core/config.py`, `src/shared/core/exceptions.py`
  - `src/shared/infra/observability.py`
- 테스트
  - `tests/unit/`: `test_state.py`, `test_fakes.py`, `test_masking.py`, `test_drive_mcp.py`, `test_notion_mcp.py`
  - `tests/graph/`: `test_screening_scenarios.py`, `test_approval_publish.py`
  - `tests/integration/`: `test_api.py`, `test_salary_mcp.py`
- 스크립트
  - `scripts/demo/state_flow.py`, `scripts/demo/run_real_llm.py`
- 설정·문서
  - `pyproject.toml` (pyyaml, pytest-asyncio 설정)
  - `docs/PROJECT_CONTEXT.md` (D14 보완, 체크리스트)
  - `docs/COMPLETION_REPORT.md`
