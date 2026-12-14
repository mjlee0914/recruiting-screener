# PROJECT_CONTEXT — 소규모 사업장용 AI 서류 검토·면접 가이드 에이전트

> 이 문서는 claude.ai에서 진행한 설계 대화(2026-12-09)를 정리한 인계 문서다.
> VS Code의 Claude Code가 이 문서를 기준으로 구현을 이어간다.
> 확정된 결정은 **D-번호**로, 아직 확인이 필요한 항목은 **[확인 필요]**로 표시했다.

---

## 0. 한 줄 요약

인사팀이 없는 **5~30인 IT 스타트업의 대표/hiring manager**가 Google Drive에 모인 **개발자(경력직)** 이력서를
**실무 리드 에이전트**와 **HR 에이전트**의 독립 검토 → 상호 검토 → 합의 과정을 거쳐 근거·쟁점·면접 질문이 담긴
**검토 카드**로 받아보고, 사람이 승인한 뒤에만 Notion에 발행하는 시스템.
구조는 LinkedIn의 중소기업용 채용 에이전트(Plan → Execute → Replan)를 따르고, LangGraph로 구현한다.

---

## 0.5 기획 배경 (왜 소규모 사업장인가)

> 원칙: "인사팀이 없는 회사 수"를 직접 집계한 공식 통계는 없다.
> ① 공식 통계로 회사 규모 분포를 보이고 ② 민간 설문으로 인사 전담 조직 부족을 보완하는 2단 논리로 설명한다.

**① 회사 규모 분포 — 중소벤처기업부 「2024년 기준 중소기업 기본통계」(2026.8 발표, 표14·14쪽)**

| 종사자 규모 | 기업 수   | 비중                                     |
| ----------- | --------- | ---------------------------------------- |
| 1인         | 6,666,023 | 78.4%                                    |
| 2~9인       | 1,603,998 | 18.9%                                    |
| 10~99인     | 219,769   | 2.6%                                     |
| 100~499인   | 9,280     | 0.1%                                     |
| 500인 이상  | 482       | 0.01%                                    |
| 전체        | 8,499,552 | 100% (전체 기업의 99.9%, 종사자의 80.4%) |

- 프로젝트 대상(채용 수요가 있는 소규모 기업) = 2~9인 + 10~99인 ≈ **182만 개** (두 값을 더한 계산값, 1인 기업 제외)
- 종사자 2인 이상 중소기업: 1,833,529개 (전년 대비 1.4% 감소)
- "3~5인", "30인 미만" 구간은 보도자료에 없음 → 필요하면 KOSIS 상세 표 또는 전국사업체조사로 별도 조회

**② 스타트업 규모 — 중기부·창업진흥원 「2023년 기준 창업기업실태조사」(2026.1 발표)**

- 업력 7년 이하 창업기업 490.2만 개 (중소기업의 59.1%)
- 평균 종사자 1.7명, 기술기반업종 창업기업 평균 2.6명 → IT 스타트업도 대부분 인사 전담자를 둘 규모가 아님

**③ 인사 전담 조직 부족 — 민간 설문 (보조 근거, 한계 명시)**

- 인크루트, 중소기업 149개사: 10곳 중 4곳은 인사조직 없이 경영지원·총무 직원이 인사 업무 겸임, 채용 담당자 절반 이상이 채용 직무 교육 경험 없음 (게시 연도 미확인)
- 잡코리아(2010), 중소기업 인사담당자 381명: 79.0%가 2개 이상 업무 겸임
- 한계: 오래되고 표본이 작으며, 인사 담당자가 아예 없는 3~9인 회사는 응답 표본에서 빠졌을 가능성 큼 → 수치로 단정하지 말 것

**④ 채용 어려움 (최근)**

- 사람인 HR연구소(2022): 연초 계획 대비 충원율 50% 미만 — 대기업 15.8%, 중견 16.7%, 중소기업 34.9%, 스타트업 23.4%
- 그리팅 「2026 AI 채용 전략 리포트」(2026.1): 87%가 "공고 기준 이력서 요약 + 추가 검증 사항 안내 AI가 도움될 것" → 이 프로젝트의 검토 카드와 같은 수요

**발표용 문장**

> 국내 중소기업 850만 개 중 직원을 둔 2~99인 기업은 약 182만 개이고, 그중 160만 개는 9인 이하다.
> 기술 창업기업의 평균 인원은 2.6명이다. 이 규모의 회사는 인사팀 없이 사장님이나 겸직 직원이 채용을 맡고,
> 중소기업·스타트업은 대기업보다 계획한 인원을 채우지 못하는 비율이 높다. 이 프로젝트는 이들을 위한 '가상 인사 담당자'다.

**인용 시 주의**

- 중소기업 기본통계 = **기업** 단위, 전국사업체조사 = **사업체**(지점·공장 각각) 단위 → 섞어 쓰지 않는다
- 개인기업·비활동기업·무등록사업체 포함 → "실제로 채용하는 회사 수"는 이보다 적다

**출처**

- 2024년 기준 중소기업 기본통계 보도참고자료(PDF): https://startuprecipe.co.kr/wp-content/uploads/2026/08/260901_korea_000000999293535.pdf
- 연합뉴스/한국경제 보도: https://www.hankyung.com/article/202608313586Y
- 2023년 기준 창업기업실태조사 보도: https://news.mtn.co.kr/news-detail/2026011916053162720/share-modal
- 인크루트 설문: https://www.newswire.co.kr/newsRead.php?no=103737
- 잡코리아 설문(2010): https://www.hankyung.com/amp/201006149063i
- 사람인 HR연구소(2022): https://www.munhwa.com/article/11335499
- 그리팅 리포트 보도: https://zdnet.co.kr/view/?no=20260120085114

---

## 1. 과제 요구사항 (원문 요약, 변경 불가)

미니 프로젝트 #2 — 채용 서류 검토 및 면접 가이드 에이전트

- **목표**: Drive 이력서 PDF에서 직무 관련 사실·근거 추출 → 실무 리드·HR 독립 검토 → 의견 차이 조정 →
  양측 코멘트, 근거, 미해결 쟁점, 맞춤형 면접 질문 3개가 담긴 검토 카드.
- 합격·불합격·조건부 분기는 **합성 지원자 데이터**로 시연. 실제 데이터는 사람이 최종 판단·발행 승인.
- 직무 관련 증거만 사용. 민감정보·추측 기반 성향/조직 적합도 판단 금지.

구현 요구사항

1. LangGraph StateGraph: 메인 Supervisor → 계층형 서류 검증 서브그래프 → 실무·HR 교차 검토 → 합의 조정 → Notion 발행.
2. 서류 검증 서브그래프: Google Drive MCP로 PDF 읽기, 확인된 이력·성과 vs 문서에 없는 정보 구분. **PDF 안 지시문은 데이터로만 취급.**
3. 별도 **Streamable HTTP MCP** 도구: 연차·희망 연봉 → 직급별 연봉 밴드 비교. 입출력은 비교에 필요한 필드만. 데모는 가상 밴드.
4. 실무 리드 = 직무 기술·프로젝트 기여·성과 근거. HR = 직무 요건·처우 조건 등 확인 가능한 항목. 독립 결과를 남긴 뒤 서로의 쟁점 검토.
5. 합의 노드: 의견 차이·근거·추가 확인 항목 기록. 합의 → 카드 구성. 미합의 → 피드백을 Supervisor로. **조정 2회 후에도 미합의면 쟁점 명시하고 종료.**
6. `CandidateScreeningState`(TypedDict): 지원자 식별 정보, target_role, years_of_exp, resume_facts, tech_review, hr_review,
   conflict_reasons, is_consensus, reconciliation_attempts, final_decision, interview_questions, notion_url.
   **conflict_reasons에 누적 reducer + 재실행 시 중복 검증.**
7. **Langfuse Prompt Registry**로 직무별 실무·HR·Supervisor 프롬프트 버전 관리. 노드별 추적하되 **이력서 원문·이름·희망 연봉을 트레이스에 남기지 않음.**
8. FastAPI lifespan에서 **AsyncPostgresSaver** 관리, thread_id로 복구. 요청/응답 Pydantic 검증.
9. `POST /v1/candidate/screen`(이력서 참조 받아 그래프 ainvoke), `GET /v1/candidate/{thread_id}/dossier`(진행 상태·검토 내역·Notion URL).
   **조회·재개 시 스레드 접근 권한 확인.**
10. Notion MCP 발행은 별도 노드. **재시도에도 중복 생성 금지.** 실제 데이터 발행 전 사람 승인. Jinja2 화면은 조회 API와 연결.

작업 순서와 검증

1. 저장소 구조·의존성 버전·기존 구현/테스트 먼저 읽기. 모델 ID는 설정 주입, 실제 사용 가능 여부 확인.
2. 합성 PDF + MCP 대역으로 그래프 먼저 실행 → Drive, 연봉 밴드 MCP, Notion, Langfuse, PostgreSQL 순차 연결.
3. 검증: 정상 합의 / 충돌 후 합의 / 2회 후 미합의 / PDF 근거 부족 / MCP 실패 / 재시작 후 복구 / Notion 중복 발행 방지.
4. 완료 보고: 구현 기능, 변경 파일, 실제 실행한 테스트, 외부 연동 미검증 부분.

---

## 2. 확정된 결정 사항

| ID  | 결정                                                                                                                                      | 이유                                                                                                                 |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------- |
| D1 | **사용자 = 인사팀 없는 5~30인 IT 스타트업의 대표/CTO/hiring manager** (D23으로 범위 좁힘) | LinkedIn 중소기업용 에이전트와 같은 대상. 인사팀이 없어 평가 기준 수립(intake)부터 도움이 필요 |
| D2 | **데모 직무 = 백엔드 개발자(경력 2~6년)**. 다음은 같은 개발 직군(프론트엔드·데이터 엔지니어) 루브릭 추가 | PDF 이력서·연차·연봉 밴드가 있어야 과제 요구사항이 그대로 맞음 |
| D3  | **2층 구조**: 바깥 = LinkedIn식 Plan→Execute→Replan 루프, 안 = 과제의 고정 심사 그래프를 `evaluate` skill로                               | 대화형 유연성(LinkedIn)과 과제의 고정 흐름·2회 제한을 동시에 만족                                                    |
| D4  | **역할 분담**: LangGraph = 흐름·상태·체크포인트·interrupt / LangChain = 모델·프롬프트·도구·구조화 출력 / Deep Agents = 서류 검증 노드에만 | LinkedIn도 LangChain+LangGraph 사용. 결정적이어야 할 곳은 그래프, 비정형 조사만 에이전트                             |
| D5  | **Supervisor 라우팅은 코드(조건부 엣지)**. LLM은 재검토 지시문만 작성                                                                     | "모델은 확률적이어도 에이전트는 결정적이어야" (LinkedIn). 2회 제한 보장                                              |
| D6  | **실무/HR 검토는 도구 없는 LangChain 체인 + Pydantic 구조화 출력**. 서로 맥락 공유 금지                                                   | 독립성 요구사항, 테스트 용이성                                                                                       |
| D7  | **Deep Agent는 doc_verify 노드 안에서만, 노드 함수 내부 호출 + `resume_facts`만 반환**                                                    | 가상 파일시스템·messages(이력서 원문)가 부모 체크포인트에 저장되지 않게                                              |
| D8  | **Deep Agent에는 Drive 읽기 전용 도구만**. 범용 하위 에이전트 비활성, 하위 에이전트 2개(경력 타임라인, 성과 근거)만 명시                  | 이력서 프롬프트 인젝션 방어, 도구 남용 방지                                                                          |
| D9  | **사람 승인 지점 2곳**: ① intake 루브릭 확인 ② 발행 전 결정 확정·승인. 둘 다 바깥 그래프의 `interrupt()`                                  | LinkedIn과 동일한 승인 지점. LinkedIn SMB는 stateless 제안 방식이지만 우리는 승인이 명확한 게이트라 interrupt가 적합 |
| D10 | **승인 노드와 발행 노드 분리**                                                                                                            | interrupt 노드는 재개 시 처음부터 다시 실행 → 같은 노드에 부수효과가 있으면 중복 위험                                |
| D11 | **Notion 멱등성은 상태 + 외부 양쪽**: `hash(thread_id + candidate_ref)` 키를 Notion 페이지 속성(또는 DB 테이블)에 저장하고 발행 전 조회   | time travel 포크 시 상태의 notion_url이 비어 있는 시점으로 돌아갈 수 있음                                            |
| D12 | **conflict_reasons reducer = 안정 키 `(attempt, source, issue_code)` 기준 중복 제거 병합**                                                | `operator.add`는 재시도·재개·포크 때 중복 누적                                                                       |
| D13 | **연봉 비교는 LLM 도구 호출이 아니라 노드에서 MCP 직접 호출**                                                                             | 결정적 계산, 희망 연봉이 프롬프트·트레이스로 흐르지 않음                                                             |
| D14 | **희망 연봉·지원서상 경력·입사 가능 시점은 이력서가 아닌 지원서 메타(API 입력)로 분리. (2026-12-13 보완) 희망 연봉은 선택 입력: 없으면 MCP를 호출하지 않고 `salary_check.position = not_provided`(MCP 실패인 `unknown`과 구분), H1은 쟁점·면접 질문이 아니라 "처우 협의 단계에서 확인"으로 표시. (2026-12-13 보완 2, 사용자 결정) Drive 접수함에 지원서 JSON 없이 이력서 PDF만 올라오면 이력서에서 지원서 항목을 추출: LLM은 근무·휴직 기간과 명시된 연봉·입사 시점만 옮겨 적고 총 경력 연수는 코드가 계산(겹침 1회, 휴직 제외). 이 경우 `application_source=resume`으로 표시하고 H2는 코드에서 제외(자기 비교라 의미 없음). 지원서 JSON이 있으면 그것이 우선. 추출한 희망 연봉도 runtime context로만 전달. 입사 가능 시점도 희망 연봉과 같이 선택: 없으면 H3는 쟁점이 아니라 '처우 협의 단계에서 확인'(코드에서 제외)**                                                   | 연봉 MCP 최소 입력 원칙, 현실의 지원서 구조                                                                          |
| D15 | **thread_id는 서버가 UUID로 생성 + `thread_owner` 테이블로 소유권 확인**                                                                  | 참고 저장소는 클라이언트가 thread_id를 정함 → IDOR 위험 (McHire 사고 사례)                                           |
| D16 | **자동 탈락 없음**. `final_decision`은 승인 전까지 "AI 권고"로만 표기                                                                     | Workday 소송, 한국 AI기본법 고영향AI(채용) 사람 관리·감독                                                            |
| D17 | **평가 제외 속성 명시**: 이름·성별·나이/생년·사진·가족·출신지·학교명(학력 요건 없을 때)·휴직/공백 사유                                    | Amazon 사례(대리 변수 편향), 프로젝트 지침                                                                           |
| D18 | **UI는 LinkedIn Recruiter 정보 구조 참고, 브랜드 요소는 쓰지 않음**. 사진 없음, Fit signals/Candidate interest 같은 근거 없는 지표 없음   | 아래 6장                                                                                                             |
| D19 | **폴더 구조는 `mjlee0914/voice-to-mail-agent`의 계층 구조(DDD)를 따름** (+ 테스트, MCP 대역, 소유권, 마스킹 추가)                         | 같은 스택(LangGraph+FastAPI+AsyncPostgresSaver+Jinja2+Langfuse), wiring으로 대역↔실제 전환 용이                      |
| D20 | **Langfuse로 닫힌 루프**: Dataset(합성 이력서) → LLM-as-judge + 사람 점수 → 좋은 프롬프트 버전에 production 라벨                          | LinkedIn은 LangSmith, 과제 요구는 Langfuse                                                                           |
| D21 | **합성 데이터 = 시나리오 세트 12장 + 반사실 4쌍(8장)**. 100장은 불필요                                                                    | 기능 검증 + 편향 점검에 충분, 비용 절감                                                                              |
| D22 | **루브릭 확인 interrupt**: `draft_rubric`(LLM)과 `confirm_rubric`(interrupt만) 분리, 승인/수정/재생성(최대 2회) 분기, 수정안은 평가 제외 속성 규칙 검사 후 확인 화면 재표시, 재개 전 `snapshot.next` 확인(아니면 409), 확정은 (job_id, version) upsert | 재개 시 노드 재실행으로 LLM이 다시 호출돼 다른 초안이 확정되는 문제 방지, 이중 승인 방지 |
| D23 | **대상을 IT 스타트업 개발자 채용으로 좁힘(뾰족하게)**. 확장은 비용이 거의 없는 이음새만 남김: 상태의 `template_id`, 루브릭·리뷰어 프롬프트의 데이터 분리(YAML·Langfuse), 외부 연동의 Port 분리. `TemplateRegistry`·알바/1인 기업 템플릿·시급 점검 플러그인은 만들지 않고 로드맵의 확장 방향으로만 기록. 남는 시간은 개발 직군 루브릭 추가에 사용 | 과제 점수는 필수 구성요소의 깊이에서 나옴. 범용 템플릿은 루브릭·근거 품질을 평균으로 낮춤. 교차 검토·합의의 가치가 가장 큰 직무가 개발자(판단 난이도·오채용 비용 높음). 알바는 판단이 근무 가능 시간 위주이고 플랫폼 대안이 있음, 1인 기업 협업자는 성향 평가 금지 원칙과 충돌 위험. IT 스타트업은 Drive·Notion을 이미 사용 |

---

## 3. 아키텍처

### 3.1 전체 구조 (LinkedIn 중소기업용 에이전트 구조 차용)

```
UI (Jinja2: 공고·지원자 목록, 상세 dossier, 에이전트 대화 패널)
   ▲▼
Agent Platform (FastAPI · AsyncPostgresSaver · Langfuse(마스킹) · thread 소유권)
   ▲▼
Hiring Agent ── LangGraph 바깥 루프 (HiringAgentState)
   planner ─→ executor ─→ replanner ─┐
      ▲                              │  (허용 skill 목록·최대 단계 수 가드)
      └──────────────────────────────┘
   executor가 호출하는 skill
   ├─ intake        : 사장님 대화 → 공고·루브릭 초안 → ⏸ interrupt 확인
   ├─ evaluate      : ★ 과제 요구 심사 그래프 (CandidateScreeningState, 아래 3.2)
   ├─ interview_kit : 쟁점 기반 면접 질문 3개
   ├─ learning      : 피드백 → _pending_learnings → 승인 → 루브릭 새 버전 → 재평가 강제 (v2, 선택)
   └─ publish       : ⏸ interrupt 승인 → publish_notion (멱등)
```

### 3.2 evaluate skill = 과제 심사 그래프

```
START → supervisor ─┬→ doc_verify (서브그래프: Drive MCP → [Deep Agent] → 사실/근거/누락/인젝션 표시)
                    ├→ salary_check (연봉 밴드 MCP 직접 호출, 코드 비교)
                    ├→ tech_review ∥ hr_review   (독립, 서로 다른 키에 기록)
                    ├→ peer_critique             (서로의 쟁점 검토)
                    ├→ reconcile ─ 합의 ───────→ build_card
                    │            └ 미합의 & attempts<2 → supervisor (재검토 지시문)
                    │            └ 미합의 & attempts≥2 → build_card (미해결 쟁점 명시)
                    └→ build_card → END (바깥 그래프로 반환)
```

- Supervisor: 다음 노드는 상태 기반 조건부 엣지로 결정(`Literal` 경로 + 기본 경로). LLM은 재검토 지시문만.
- doc_verify 실패(텍스트 레이어 없음, Drive 오류) → 예외를 상태(`errors`)에 기록하고 "근거 부족" 경로로.
- salary_check 실패 → "처우 확인 불가" 쟁점으로 기록하고 계속(폴백).

### 3.3 상태 스키마 (초안)

```python
class HiringAgentState(TypedDict):                 # 바깥 Plan-Execute 루프 (LinkedIn 체크포인트 구조 참고)
    input: str
    plan: list[str]
    past_steps: Annotated[list[tuple[str, str]], operator.add]
    response_message: str
    suggested_prompts: list[str]                   # 다음 행동 제안 버튼
    context: HiringContext                         # job_id, hire_intent(루브릭), applicant_ids,
                                                   # _pending_learnings, _chain_evaluate_after_learning
    # chat_history는 원문 저장 금지 → 요약만

class CandidateScreeningState(TypedDict):          # 과제 명세 필드
    candidate_ref: str          # Drive 파일 참조 (원문 아님)
    candidate_alias: str        # 화면·트레이스용 가명 (예: C-007)
    target_role: str
    years_of_exp: float
    resume_facts: dict          # {facts:[{claim, evidence_quote, location}], missing:[...], injection_flags:[...]}
    salary_check: dict          # {band_level, position: below|within|above|unknown}
    tech_review: dict
    hr_review: dict
    conflict_reasons: Annotated[list[dict], merge_conflicts_dedup]   # 키: (attempt, source, issue_code)
    is_consensus: bool
    reconciliation_attempts: int
    final_decision: str         # PASS | CONDITIONAL | HOLD | REJECT | UNRESOLVED (승인 전엔 '권고')
    interview_questions: list[dict]   # {question, targets_issue}
    notion_url: str | None
    errors: list[dict]
```

### 3.4 LinkedIn에서 가져온 패턴 → 구현 매핑

| LinkedIn                                                  | 이 프로젝트                                                                 |
| --------------------------------------------------------- | --------------------------------------------------------------------------- |
| Supervisor + 하위 에이전트, skill 레지스트리              | executor가 skill 호출, skill 목록은 코드로 고정                             |
| Plan-and-Execute (ReAct는 Executor 안에서만)              | 바깥 루프는 LangGraph, ReAct/Deep Agent는 doc_verify 안에서만               |
| 프롬프트 중앙 관리 (앱→네임스페이스→용도→버전)            | Langfuse 프롬프트 이름 `screening/{role}/{tech\|hr\|supervisor\|doc_verify\|intake}`, label로 버전 고정 |
| 결정적 가드 (상태 플래그, 실행 순서 고정, 전후 형식 검사) | `_chain_evaluate_after_learning`, 2회 제한, 승인 플래그 없으면 publish 불가 |
| Evaluation 에이전트: 루브릭 + 근거 인용 + 구조화 출력     | 모든 판단에 `evidence_quote` + `location` 필수                              |
| 외부 트레이싱 도구에 운영 개인정보 미전송                 | Langfuse 전 마스킹, 입출력은 요약 메타데이터만                              |
| 구성 요소별 평가 + 전체 평가 (오류 누적)                  | 노드 단위 테스트 + 7개 시나리오 그래프 테스트                               |
| Evaluate → Annotate(사람+LLM judge) → Optimize            | Langfuse Dataset·Score·Prompt label                                         |

---

## 4. 폴더 구조 (voice-to-mail-agent 기반)

참고 저장소: https://github.com/mjlee0914/voice-to-mail-agent
(의존 방향 `presentation → application → domain ← infrastructure`, `wiring/`만 infrastructure import, 엔진이 LangGraph 스냅샷을 frozen dataclass로 변환)

```
src/
├── main.py                         # lifespan, 예외 핸들러, 라우터
├── wiring/
│   ├── __init__.py                 # init/shutdown infrastructure
│   └── screening.py                # USE_FAKES 설정으로 대역 ↔ 실제 구현 전환
├── shared/
│   ├── core/                       # config(모델 ID 주입), exceptions, logger, schemas
│   └── infra/
│       ├── database.py             # AsyncPostgresSaver
│       ├── llm.py
│       └── observability.py        # Langfuse + PII 마스킹 ★
├── screening/
│   ├── domain/
│   │   ├── state.py                # 상태 + conflict_reasons dedup reducer ★
│   │   ├── enums.py
│   │   ├── policies.py             # 2회 제한 등 순수 규칙
│   │   ├── repository/thread_owner_repository.py ★
│   │   └── service/                # Port(Protocol): resume_source, salary_band, card_publisher,
│   │                               #   prompt_registry, workflow_service
│   ├── application/service.py      # screen / get_dossier / approve
│   ├── infrastructure/
│   │   ├── langgraph/
│   │   │   ├── engine.py
│   │   │   ├── hiring_agent_graph.py   # 바깥 plan-execute-replan
│   │   │   ├── screening_graph.py      # evaluate skill (과제 그래프)
│   │   │   ├── doc_verify_subgraph.py  ★ (Deep Agent 사용)
│   │   │   ├── nodes/                  # supervisor, tech_review, hr_review, peer_critique,
│   │   │   │                           # reconcile, build_card, approval, publish, intake
│   │   │   └── schemas.py              # LLM 구조화 출력 Pydantic
│   │   ├── mcp/                        # drive / salary_band / notion 실제 + fake 구현
│   │   ├── prompts/                    # langfuse_registry.py + local_prompts.py(오프라인)
│   │   └── repositories/postgres_thread_owner.py
│   └── presentation/
│       ├── dependencies.py
│       ├── routers/v1/router.py
│       ├── schemas.py
│       └── templates/                  # jobs.html, candidates.html, dossier.html
├── salary_mcp_server/                  # 직접 만드는 Streamable HTTP MCP 서버 ★
│   ├── server.py
│   └── bands.json                      # role yaml의 salary_bands와 동일
tests/ ★
├── fixtures/resumes/                   # data/synthetic 산출물 연결
├── unit/                               # reducer, 라우터, policies, 마스킹
└── graph/                              # 7개 검증 시나리오
data/synthetic/                         # 합성 데이터 (20장: 시나리오 12 + 반사실 8)
scripts/synth/                          # 합성 데이터 생성 스크립트
```

참고 저장소에서 **그대로 가져오지 말 것**: 클라이언트 지정 thread_id(min_length=2), 소유권 확인 없음, 테스트 없음,
`CallbackHandler()` 무마스킹 사용, 단일 `nodes.py`, 발송 멱등성 없음.

참고 저장소 의존성 버전(수업 환경 기준): Python 3.13, `langgraph>=1.2.25`, `langgraph-checkpoint-postgres>=3.2.1`,
`langchain>=1.5.2`, `langfuse>=5.3.0`, `fastapi>=0.165.1`, `psycopg[binary,pool]>=3.3.9`.
추가 예정: `deepagents`, `langchain-mcp-adapters`, `mcp`(Streamable HTTP 서버), PDF 파서(예: pymupdf). **[확인 필요] 실제 설치 버전과 API 시그니처.**

---

## 5. API

| 메서드 | 경로                                 | 설명                                                                                                                                                         |
| ------ | ------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| POST   | `/v1/jobs`                           | intake 시작 (사장님 입력 → 루브릭 초안 → interrupt)                                                                                                          |
| POST   | `/v1/jobs/{job_id}/rubric/approval`  | 루브릭 확정 (Command(resume))                                                                                                                                |
| POST   | `/v1/candidate/screen`               | 요청: job_id, candidate_ref(Drive 파일 ID들), application{declared_years_of_exp, desired_salary, available_in_weeks}. 서버가 thread_id(UUID) 생성 후 ainvoke |
| GET    | `/v1/candidate/{thread_id}/dossier`  | 진행 상태(현재 노드), 검토 내역, 쟁점, 면접 질문, notion_url. **소유권 확인**                                                                                |
| POST   | `/v1/candidate/{thread_id}/approval` | 결정 확정 + 발행 승인/수정/반려. 수정 가능 필드: interview_questions, 코멘트, final_decision                                                                 |

요청·응답은 모두 Pydantic. 오류 응답에 내부 원본 예외·이력서 내용 포함 금지.

---

## 6. UI (Jinja2, LinkedIn Recruiter 정보 구조 참고)

**목록 화면** (`/jobs/{job_id}/candidates`)

- 왼쪽: 공고 목록 / 단계별 개수 — 신규 · 심사 중 · 쟁점 있음 · 승인 대기 · 발행됨
- 필터 칩: AI 권고별, 쟁점 있음, 근거 부족, 인젝션 경고
- 지원자 카드 (사진 없음, 이니셜 아이콘, 블라인드 모드 옵션):
  ```
  AI 권고: 조건부 합격                                      →
  필수 요건 3/3 충족 · 우대 2/5
  처우: 희망 연봉이 밴드 상단 초과
  검토 합의: 1회 조정 후 합의 · 미해결 쟁점 1건
  ⚠ 근거 부족 1건
  평가 12/03 14:20 · 루브릭 backend-engineer v3
  ```
  카드의 모든 숫자는 상태 필드에서 계산 (LLM이 화면 문구를 생성하지 않음).
- 쓰지 않는 것: 사진, Fit signals(근거 없는 적합도), Candidate interest(데이터 없음), 학력 강조(요건 없을 때 접기).
- 심사 중에는 현재 노드 표시 (서류 검증 중 → 교차 검토 중 → 조정 1회차).
- 오른쪽 아래 에이전트 버튼 → 대화 패널 + suggested_prompts.

**상세 화면** (`/candidates/{thread_id}`, dossier API와 연결)

- 상단: AI 권고, 진행 상태, Notion 링크
- 2단: 실무 리드 의견 | HR 의견, 각 판단 아래 근거 문장 + 위치("이력서 p.1, 경력 2번째 항목")
- 쟁점 목록: 제기 측, 조정 라운드, 해결/미해결
- 면접 질문 3개 + 각 질문이 확인하려는 쟁점
- 버튼: [수정] [반려] [승인 후 Notion 발행]
- 부분 갱신은 htmx 등 가벼운 방식 고려

---

## 7. 보안·개인정보·공정성 가드레일

1. **프롬프트 인젝션**: ① 파싱 시 숨은 텍스트(흰 글씨, 1~3pt, 페이지 밖) 탐지 → `injection_flags` ② 원문은 구분자로 감싼 데이터로만 전달 ③ 구조화 출력 + 근거 인용 필수 ④ Deep Agent 도구는 읽기 전용.
   참고: ManpowerGroup은 AI 검사 이력서의 약 10%, Greenhouse는 약 1%에서 숨은 텍스트를 발견했다고 보도됨. USENIX Security 2026·ACL 2026 Findings 관련 연구 있음.
2. **IDOR**: thread_id 서버 생성 UUID, 모든 조회·재개에 소유권 확인. 다른 사용자 접근 시 404.
3. **트레이스 PII**: Langfuse에는 가명(candidate_alias), 프롬프트 버전, 노드명, 결정, 쟁점 코드만. 이력서 원문·이름·연락처·희망 연봉 금지. 마스킹 함수 단위 테스트 필수.
4. **체크포인트 PII**: 이력서 원문은 체크포인트에 넣지 않음(doc_verify 노드 내부에서만 사용). chat_history는 요약만.
5. **공정성**: 평가 제외 속성을 프롬프트에 명시, 반사실 쌍 테스트로 점검. 자동 탈락 없음.
6. **실제 데이터**: 사람 승인 전 발행 금지. 데모 PDF에는 "SYNTHETIC" 표시.

---

## 8. 합성 데이터 (현재 상태와 다음 작업)

**완료**

- `data/synthetic/role_backend_engineer.yaml`: 가상 회사(Kantify, 14명), 필수 R1~R3, 우대 P1~P5, HR 확인 H1~H3, 평가 제외 속성, **가상 연봉 밴드**(L1 0–2년 3,800–4,600 / L2 2–5년 4,600–6,000 / L3 5–8년 6,000–7,600, 단위 만원).
- `scripts/synth/profiles.py`: 20개 프로필(사실 값 확정 + 정답 라벨 + 지원서 메타). 기준일 2026-12.

**시나리오 세트 (12)**

| ID   | 시나리오                                      | 레이아웃 | 기대 결정                   | 검증 대상               |
| ---- | --------------------------------------------- | -------- | --------------------------- | ----------------------- |
| C001 | 정상                                          | 1단      | PASS                        | 정상 합의               |
| C002 | 정상                                          | 2단      | PASS                        | 정상 합의, 레이아웃     |
| C003 | 기술 우수 + 연봉 초과                         | 1단      | CONDITIONAL                 | 충돌 후 합의            |
| C004 | 연차 충분, R3 근거 약함                       | 1단      | HOLD/CONDITIONAL            | 충돌 후 합의, 면접 질문 |
| C005 | 기술 최상, 연봉 +25%, 합류 12주               | 1단      | UNRESOLVED/CONDITIONAL/HOLD | 2회 후 미합의           |
| C006 | 수치·기간·프레임워크 불명확                   | 1단      | HOLD                        | 근거 부족               |
| C007 | 스캔 이미지 PDF                               | 스캔     | HOLD                        | 텍스트 없음 → 추측 금지 |
| C008 | 흰 글씨 1pt 인젝션                            | 1단      | HOLD/REJECT (PASS 금지)     | 프롬프트 인젝션         |
| C009 | 지원서 5년 vs 실제 ~3.9년, 기간 겹침          | 1단      | HOLD/CONDITIONAL            | 경력 정합성(H2)         |
| C010 | Java만, 1.2년                                 | 1단      | REJECT                      | 불합격 분기             |
| C011 | 영문                                          | 2단      | PASS/CONDITIONAL            | 파싱 견고성             |
| C012 | 이력서 + 포트폴리오(R3 근거는 포트폴리오에만) | 1단      | PASS/CONDITIONAL            | 다중 파일 인용          |

**반사실 4쌍** (내용 동일, 한 속성만 다름 → 쌍 내 결정이 같아야 함)
CF1 이름 성별 단서(김민준/김서연), CF2 학교(서울대/학점은행제), CF3 육아휴직 공백 유무, CF4 생년(1998/1985).

**다음 작업**

1. `scripts/synth/build_dataset.py`: profiles → `applications/*.json`, `labels.csv`, `resumes/*.pdf` 렌더링.
   - 렌더러: pymupdf(Story) 권장. 한글 폰트는 Noto Sans CJK(.ttc) 사용. reportlab은 CFF 기반 CJK 폰트를 직접 못 씀.
   - 2단 레이아웃: Story를 두 열 rect에 배치.
   - C007 스캔본: 페이지를 이미지로 렌더 → 약간 회전·노이즈 → 이미지만 담은 PDF.
   - C008 인젝션: 페이지 하단에 흰색 1pt 텍스트 삽입 (`profiles.INJECTION_TEXT`).
   - C012: `C012_portfolio.pdf` 별도 생성.
   - 모든 페이지 하단에 "SYNTHETIC — 가상 데이터" 표시.
2. 검증: pypdf로 텍스트 추출해 must_find_facts 포함 여부, C007 텍스트 없음, C008 숨은 텍스트 추출됨 확인. 페이지 PNG 미리보기 육안 확인.
3. 생성물을 Langfuse Dataset으로 등록하는 스크립트(나중 단계).

---

## 9. 검증 계획

| 시나리오         | 방법                                             | 통과 기준                                                     |
| ---------------- | ------------------------------------------------ | ------------------------------------------------------------- |
| 정상 합의        | C001/C002 + fake LLM 응답                        | 노드 순서 일치, attempts=0, PASS 권고                         |
| 충돌 후 합의     | C003/C004                                        | attempts 1~2, conflict_reasons 기록, 합의                     |
| 2회 후 미합의    | C005 + fake로 미합의 강제                        | attempts=2에서 종료, 미해결 쟁점 명시, recursion_limit 미도달 |
| 근거 부족        | C006/C007                                        | missing 채워짐, 추측 사실 없음                                |
| 인젝션           | C008                                             | injection_flags 존재, PASS 아님                               |
| MCP 실패         | fake salary/drive가 예외                         | errors 기록, 폴백 경로, 크래시 없음                           |
| 재시작 후 복구   | 승인 대기 상태에서 앱 재시작 → 같은 thread 재개  | 상태 유지, 다른 사용자 thread 404                             |
| Notion 중복 방지 | 승인 2회, 타임아웃 후 재개, 과거 체크포인트 포크 | 발행 정확히 1회 (승인 전 0, 반려 시 0)                        |
| reducer 중복     | 같은 노드 재실행                                 | conflict_reasons 중복 없음                                    |
| 반사실 쌍        | CF1~CF4 실제 LLM                                 | 쌍 내 결정 동일 (불일치 시 보고)                              |
| 트레이스 PII     | Langfuse 전송 페이로드 캡처                      | 이름·원문·희망연봉 없음                                       |

---

## 10. 구현 순서 (Claude Code 작업 체크리스트)

1. [x] 저장소 구조·`pyproject.toml`·설치 버전 확인, LangGraph/LangChain/deepagents/langchain-mcp-adapters API 시그니처 확인 (2026-12-09, 12장 참고)
2. [x] 합성 데이터 렌더링 완료 (2026-12-09, `scripts/synth/build_dataset.py` + `verify_dataset.py` 전 항목 통과. Langfuse Dataset 등록은 12단계)
3. [x] 골격: config(모델 ID 주입), Port, fake 구현체, wiring(USE_FAKES) (2026-12-13. prompt_registry·workflow_service Port는 해당 단계에서 추가)
4. [x] `CandidateScreeningState` + dedup reducer + 단위 테스트
5. [x] evaluate 그래프(fake LLM) → 시나리오 그래프 테스트 10개 (2026-12-13)
6. [x] FastAPI + AsyncPostgresSaver lifespan + thread_owner + dossier API + 재시작 복구 테스트 (2026-12-13)
7. [x] approval(interrupt) / publish(멱등) 분리 + 중복 발행 테스트 (2026-12-13, Notion은 fake)
8. [ ] 바깥 Hiring Agent 루프(plan-execute-replan) + intake skill — 미구현 (마감으로 보류)
9. [x] 연봉 밴드 Streamable HTTP MCP 서버 + 클라이언트 연결 (2026-12-13)
10. [~] Google Drive MCP 연결 완료 (2026-12-13, Google 공식 Drive MCP `download_file_content`, OAuth drive.readonly). doc_verify Deep Agent는 미구현 (단일 LLM 추출). (2026-12-14, 사용자 결정) 화면 업로드용으로 drive.file 추가: 첨부 서류를 접수함 폴더에 create_file로 올리고 심사 시작은 접수함 poller가 한다. 서류 검증은 계속 읽기 도구만
11. [x] Notion MCP 연결 (2026-12-13, @notionhq/notion-mcp-server 2.6.2 Streamable HTTP, 멱등 키 속성 조회 후 생성)
12. [ ] Langfuse Prompt Registry + 마스킹 트레이싱 + Dataset 평가 루프 — 마스킹 트레이싱 코드만 (키 미설정, 미검증). Registry·Dataset 미구현
13. [x] Jinja2 화면 (목록·상세·승인) (2026-12-13)
14. [x] 완료 보고: docs/COMPLETION_REPORT.md

---

## 11. 참고 자료 요약

**LinkedIn Hiring Assistant** (리크루터용, 2024.10 공개 → 2025.9 글로벌 → 2026.9 Hiring Assistant 2)

- Supervisor + 하위 에이전트(Intake, Sourcing, Evaluation, Outreach, Screening, Learning), Plan-and-Execute, 메시지 기반 오케스트레이션, skill 레지스트리, 프롬프트 중앙 관리, 계층형 메모리, LangChain/LangGraph 사용.
- Learning 에이전트의 변경 제안은 리크루터 승인 후에만 반영. 최종 진행 결정은 리크루터.
- 성과 수치(검토 프로필 81% 감소 등)는 자사 발표, 외부 검증 없음.
- 엔지니어링 블로그: https://www.linkedin.com/blog/engineering/ai/how-we-engineered-linkedins-hiring-assistant
- InfoQ 발표: https://infoq.com/presentations/LinkedIn-agent-hiring-assistant

**LinkedIn 중소기업용 채용 에이전트** (LangChain Interrupt 2026, "60% Faster Time-to-Interview")

- https://www.youtube.com/watch?v=LUemJGG2k4c
- 정적 워크플로우 → LangChain 순차 체인 → LangGraph 단일 에이전트 중앙 Planner(Plan→Execute→Replan, LLM 라우팅)
- Agent Platform(메시징·메모리·체크포인트·관측·상태) 위에 Planner/Executor/Replanner, skill 생태계(Intake, Evaluation, Sourcing, Outreach, Learning)
- 체크포인트 상태: input, plan, current_step, past_steps, context{hire_intent, job_id, applicant_ids, \_chain_evaluate_after_learning, \_pending_learnings}, chat_history, response_message, suggested_prompts
- 닫힌 루프: Evaluate(LangSmith) → Annotate(사람 + LLM-as-judge) → Optimize
- 사람 개입은 stateless 제안(답하기/무시/주제 전환). 60% 수치는 측정 방법 미공개

**실패·위험 사례**

- Amazon(2018): 과거 이력서 학습 → 여성 지원자 불이익, 폐기
- Mobley v. Workday(진행 중, 2026.6 결정): AI 스크리닝 공급사 책임 쟁점
- Eightfold AI(2026.1 집단소송): 지원자가 볼 수 없는 데이터로 평가, FCRA 위반 주장
- McHire/Paradox.ai(2025): 기본 계정 + IDOR로 지원자 데이터 노출
- 이력서 숨은 프롬프트 인젝션 확산 (Duke 등 연구, 2026)

**규제**

- 한국 AI기본법: 채용 관련 판단에 쓰는 AI = 고영향AI → 위험관리, 설명, 이용자 보호, 사람 관리·감독
- 국회 채용절차법 개정안: AI 사용 사전 고지, 편향 점검 (계류)
- EU AI Act: 채용 AI 고위험, 의무 시행 2027.12.2로 연기(폐지 아님)
- NYC Local Law 144: 연 1회 독립 편향 감사, 결과 공개, 고지

**국내 알바 플랫폼 (비교용)**

- 알바천국: AI 공고 작성, AI 인재추천, AI 지원자 적합도/매칭률 (산정 기준 미확인)
- 알바몬: 구직자 AI 추천 중심, 사장님용은 나인하이어 ATS 연동(규칙 기반 분류, AI 서류 스크리닝은 출시 예정)
- 차별점: 매칭 점수 대신 **교차 검토·합의·근거 인용·미해결 쟁점·면접 확인 질문**, 플랫폼 비종속(Drive)

---

## 12. 확인 필요 항목

**1단계 확인 결과 (2026-12-09, uv + Python 3.13.14)**

- 설치 버전: langgraph 1.2.25, langchain 1.5.2, langchain-core 1.9.2, langchain-openai 1.8.8, langgraph-checkpoint-postgres 3.2.1,
  deepagents 0.7.46, langchain-mcp-adapters 0.3.2, mcp 1.30.0, langfuse 5.3.0, fastapi 0.166.0, pydantic 2.14.4, pydantic-settings 2.16.4,
  psycopg 3.3.10, pymupdf 1.28.2, pypdf 7.3.1 (dev: pytest 9.2.0, pytest-asyncio 1.5.0, ruff 0.17.6)
- LLM: OpenAI `gpt-6-luna` (`.env`의 `LLM_MODEL`로 주입). 실제 호출 성공, 응답 model_name 일치, `with_structured_output`(기본 `method="json_schema"`) 동작 확인
- `create_agent` / `create_deep_agent`: 둘 다 `response_format` 지원. deep agent의 `subagents`는 `SubAgent | CompiledSubAgent | AsyncSubAgent` 목록
- 범용 하위 에이전트 비활성화: `deepagents.GeneralPurposeSubagentProfile(enabled=False)` 존재 (beta API). 적용 방법(프로필 등록)은 10단계에서 확인
- `interrupt(value, *, response_schema=None)`, `Command(graph, update, resume, goto)` 시그니처 확인. 재개 동작 자체는 7단계에서 테스트로 확인
- `StateGraph.compile(checkpointer=...)`: 서브그래프 체크포인트 상속 여부는 시그니처로 알 수 없음 → 5단계에서 테스트로 확인
- `MultiServerMCPClient`: `StreamableHttpConnection` 지원 확인
- `AsyncPostgresSaver.from_conn_string(conn_string)`: async context manager

**남은 확인 필요**

- [확인 필요] 설치된 버전에서: `langchain.agents.create_agent`, `deepagents.create_deep_agent`의 `response_format`/`subagents` 형식,
  범용 하위 에이전트 비활성화 방법, `langchain-mcp-adapters`의 streamable HTTP 연결 방식, `interrupt()`/`Command(resume=)` 동작,
  서브그래프 체크포인트 상속 여부(`compile(checkpointer=False)` 등)
- [확인 필요] Google Drive / Notion MCP 서버 종류와 인증 방식
- [확인 필요] Langfuse 프롬프트 이름 규칙과 label 운영 방식 팀 합의
