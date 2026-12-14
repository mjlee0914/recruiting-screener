<a id="readme-top"></a>

<p align="right"><strong>한국어</strong> | <a href="README.en.md">English</a></p>

![Status](https://img.shields.io/badge/status-demo%20(MVP)-blue)
![Python](https://img.shields.io/badge/python-3.13%2B-3776AB?logo=python&logoColor=white&labelColor=3776AB)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)

<p align="center">
  <img src="docs/demo.gif" alt="시연: 홈 → 공고별 지원자 목록 → 직접 심사 시작에서 서류 첨부·제출 → Drive 접수함 → 자동 심사된 검토 카드와 Drive 원본 링크" width="900" />
  <br />
  <sub>화면에서 가상 이력서·포트폴리오를 첨부해 제출하면 Drive 접수함에 올라가고, 실제 LLM이 약 40초 만에 심사해 근거 인용 검사를 거친 검토 카드가 나온다. 이름은 화면 전용 가명이다.</sub>
</p>

<div align="center">
  <h3 align="center">recruiting-agent</h3>
  <p align="center">
    인사팀 없는 작은 IT 스타트업을 위한 개발자 서류 검토 · 면접 가이드 에이전트
    <br />
    실무 관점과 처우 관점의 교차 검토 → 합의 → 근거가 담긴 검토 카드
  </p>
</div>

> **데모(MVP) 단계다.** 심사 그래프, 사람 승인, Notion 발행, Drive 자동 접수, 화면까지 실제 연동으로 동작한다.
> _(예정)_ 으로 표시한 부분(바깥 에이전트 루프·intake, Deep Agent 서류 검증, Langfuse 연결)은 아직 구현되지 않았다.
> 모든 시연은 **합성(가상) 지원자 데이터**로 진행한다. 구현·검증 상세는 [docs/COMPLETION_REPORT.md](docs/COMPLETION_REPORT.md)에 있다.

<details>
  <summary>목차</summary>
  <ol>
    <li><a href="#빠른-시작">빠른 시작</a></li>
    <li><a href="#프로젝트-기획-의도">프로젝트 기획 의도</a></li>
    <li><a href="#누구를-위한-도구인가">누구를 위한 도구인가</a></li>
    <li><a href="#무엇을-해주나">무엇을 해주나</a></li>
    <li><a href="#어떻게-동작하나">어떻게 동작하나</a></li>
    <li><a href="#화면">화면</a></li>
    <li><a href="#기존-서비스와-무엇이-다른가">기존 서비스와 무엇이 다른가</a></li>
    <li><a href="#신뢰와-안전-설계">신뢰와 안전 설계</a></li>
    <li><a href="#아키텍처">아키텍처</a></li>
    <li><a href="#기술-스택">기술 스택</a></li>
    <li><a href="#합성-데이터와-검증">합성 데이터와 검증</a></li>
    <li><a href="#로드맵">로드맵</a></li>
    <li><a href="#참고-자료">참고 자료</a></li>
  </ol>
</details>

---

## 빠른 시작

```bash
uv sync
uv run pytest -q                      # 외부 연동 없이 fake 구현체로 전체 테스트
uv run uvicorn src.main:app           # fake 모드로 앱 실행 (DB·키 불필요)
# 화면: http://127.0.0.1:8000/demo/login?user=demo  (데모 로그인, 실제 인증 아님)
```

외부 서비스는 설정 스위치로 하나씩 실제 구현으로 바꾼다.

| 스위치 | fake | 실제 |
| --- | --- | --- |
| `LLM_BACKEND` | 정해진 답을 돌려주는 가짜 LLM | `openai` (모델 ID는 `LLM_MODEL`로 주입) |
| `RESUME_SOURCE` | 로컬 합성 PDF | `drive` (Google 공식 Drive MCP, OAuth `drive.readonly` + 화면 업로드용 `drive.file`) |
| `SALARY_BACKEND` | 메모리 연봉 밴드 | `mcp` (직접 만든 Streamable HTTP MCP 서버) |
| `CARD_PUBLISHER` | 메모리 | `notion` (Notion 공식 MCP 서버) |
| `DATABASE_URL` | 없으면 메모리 체크포인터 | PostgreSQL (`AsyncPostgresSaver`, 재시작 후 복구) |

**Drive 자동 접수**: `RESUME_SOURCE=drive`에 `DRIVE_INBOX_FOLDER_ID`를 주면 앱이 그 폴더를 60초마다 확인한다.
이력서 PDF만 올려도 심사가 시작되고, 같은 이름의 지원서 JSON(`C001.pdf` + `C001.json`)이 있으면 지원서 정보를 우선 쓴다.
`홍길동_이력서.pdf` · `홍길동_포트폴리오.pdf` · `홍길동_자기소개서.pdf`처럼 **파일 이름에서 '이력서·포트폴리오·resume·CV·백엔드·연도·v2' 같은 단어를 뺀 나머지가 같으면 한 지원자**로 묶어 한 번만 심사한다.
나눠 올려도 함께 읽도록 30초 기다리고, 심사가 시작된 뒤 올라온 서류는 따로 심사하지 않고 화면에 알린다.
시작만 자동이고, 결정 확정과 Notion 발행은 언제나 사람이 승인한다.

**화면에서 첨부**: 공고 화면의 **직접 심사 시작**에서 이력서 PDF와 추가 서류(최대 4개)를 첨부하면 접수함 폴더에 올린 뒤 바로 확인해 심사를 시작한다.
Drive에는 `web1a2b3c4d_이력서.pdf`처럼 무작위 키와 서류 종류만 붙인 이름으로 올라가고, 원래 파일 이름은 남지 않는다.
Drive에 쓰기 위해 OAuth `drive.file`(이 앱이 만든 파일에만 쓰기)을 함께 받는다. 예전에 `drive.readonly`만으로 로그인했다면 `scripts/google_oauth_login.py`를 다시 실행한다.

전체 실행 순서(Postgres, 연봉 MCP 서버, Google 로그인, Notion MCP 서버)는 [완료 보고서의 실행 방법](docs/COMPLETION_REPORT.md#1-실행-방법)에 있다.

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 프로젝트 기획 의도

국내 중소기업 약 850만 개 중 **직원을 둔 2~99인 기업은 약 182만 개**이고, 그중 **160만 개는 9인 이하**다.[^sme]
업력 7년 이하 창업기업의 평균 인원은 1.7명, 기술기반 창업기업도 평균 2.6명이다.[^startup]

이 규모의 회사는 인사 전담 조직을 두기 어렵다. 중소기업 10곳 중 4곳은 인사조직 없이 경영지원·총무 직원이 인사 업무를 겸하고,
채용 담당자의 절반 이상은 채용 직무 교육을 받은 적이 없다는 조사도 있다.[^hrteam]
더 작은 회사에서는 대표가 직접 채용을 맡는 경우가 많다.

그래서 이런 문제가 생기기 쉽다 _(기획 가설)_.

- 평가 기준 없이 이력서를 "감"으로 훑어본다
- 기술은 좋아 보이는데 연봉이 맞는지, 경력 기간이 맞는지 확인하지 못한다
- 면접에서 무엇을 물어봐야 할지 정리되지 않은 채 들어간다
- 이력서가 생성형 AI로 다듬어져 있어 문장만으로는 실제 역량을 가리기 어렵다
  (2025년 제출된 자기소개서의 64.4%가 생성형 AI로 작성된 것으로 추정된다)[^aicv]

중소기업과 스타트업은 대기업보다 계획한 인원을 채우지 못하는 비율이 높다.[^saramin]
작은 회사일수록 **한 번의 채용 실수가 더 크게 남는다.**

> 이 프로젝트는 작은 회사를 위한 **'가상 인사 담당자'** 다.
> 결정은 사람이 하고, AI는 근거와 확인할 것을 정리해 준다.

### 왜 IT 스타트업 개발자 채용부터인가

문제는 182만 개 소규모 기업 전체의 문제지만, 첫 대상은 **판단이 가장 어렵고 잘못 뽑았을 때 비용이 가장 큰 곳**으로 좁혔다.

| 기준                  | IT 스타트업 개발자 채용                   | 매장·알바 채용                 | 1인 기업 협업자      |
| --------------------- | ----------------------------------------- | ------------------------------ | -------------------- |
| 지원 자료             | 이력서·포트폴리오가 길고 검증할 것이 많음 | 짧은 지원서 폼                 | 포트폴리오 중심      |
| 판단의 어려움         | 높음 (기술 근거, 성과의 진위)             | 낮음 (근무 가능 시간이 대부분) | 중간                 |
| 잘못 뽑았을 때 비용   | 큼                                        | 상대적으로 작음                | 큼                   |
| 기존 대안             | 인사팀이 없어 사실상 없음                 | 알바 플랫폼이 이미 제공        | 프리랜서 플랫폼      |
| 업무 도구             | Google Drive·Notion을 이미 사용           | 거의 사용하지 않음             | 일부 사용            |
| 성향 평가로 흐를 위험 | 낮음                                      | 중간                           | 높음 ("협업 스타일") |

교차 검토와 합의 구조가 가장 큰 차이를 만드는 곳이 개발자 채용이다.
다른 직무로의 확장은 [로드맵](#로드맵)의 확장 방향에 남겨 두고, 지금은 이 영역의 깊이에 집중한다.

[^sme]: 중소벤처기업부, 「2024년 기준 중소기업 기본통계」(2026.8), 표14 종사자규모별 중소기업 수 — 2~9인 1,603,998개, 10~99인 219,769개 (182만 개는 두 값을 더한 값). [보도참고자료 PDF](https://startuprecipe.co.kr/wp-content/uploads/2026/08/260901_korea_000000999293535.pdf) · [연합뉴스 보도](https://www.hankyung.com/article/202608313586Y)

[^startup]: 중소벤처기업부·창업진흥원, 「2023년 기준 창업기업실태조사」(2026.1). [보도](https://news.mtn.co.kr/news-detail/2026011916053162720/share-modal)

[^hrteam]: 인크루트, 중소기업 149개사 설문 (게시 연도 미확인, 표본이 작아 참고용). [보도](https://www.newswire.co.kr/newsRead.php?no=103737) · 참고: 잡코리아(2010) 중소기업 인사담당자의 79.0%가 2개 이상 업무 겸임 [보도](https://www.hankyung.com/amp/201006149063i)

[^aicv]: 무하유·몬스터, 2026 AI 채용 트렌드 리포트. [전자신문 보도](https://www.etnews.com/20260109000170)

[^saramin]: 사람인 HR연구소, 2022 채용결산 설문(365개사) — 연초 계획 대비 충원 50% 미만: 대기업 15.8%, 중견 16.7%, 중소기업 34.9%, 스타트업 23.4%. [문화일보 보도](https://www.munhwa.com/article/11335499)

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 누구를 위한 도구인가

| 대상                                                             | 상황                                                                                                    |
| ---------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------- |
| **인사팀 없는 5~30인 IT 스타트업의 대표 / CTO / hiring manager** | 개발자(경력직) 1~2명을 뽑는데 지원자가 수 명~수십 명. 기술은 알아도 처우·경력 검증까지 챙길 사람이 없음 |
| **비개발 직군 대표 / 겸직 채용 담당자**                          | 개발자를 뽑아야 하는데 기술 수준을 판단하기 어려움                                                      |

첫 데모 직무는 "14인 커머스 스타트업의 백엔드 개발자(경력 2~6년)"이다.
다음 단계로 같은 개발 직군 안에서 프론트엔드·데이터 엔지니어 루브릭을 추가해,
**그래프 코드를 고치지 않고 루브릭과 리뷰어 프롬프트만으로 직무를 늘릴 수 있음**을 보여줄 예정이다 _(예정)_.

## 무엇을 해주나

1. **평가 기준 만들기** — "백엔드 개발자 한 명 뽑고 싶어"라고 말하면 필수·우대 요건과 연봉 밴드가 담긴 루브릭 초안을 만들고, 대표가 확인·수정한 뒤 확정한다.
2. **이력서에서 사실과 근거 추출** — Google Drive 접수함에 올리거나 화면에서 첨부한 이력서·포트폴리오 PDF에서 *확인된 경력·성과*와 *문서에 없는 정보*를 구분한다. 모든 사실에는 원문 근거 위치가 붙는다.
3. **두 관점의 독립 검토**
   - **실무 리드 에이전트**: 직무 기술, 프로젝트 기여, 성과 근거
   - **HR 에이전트**: 필수 요건 충족, 희망 연봉 vs 연봉 밴드, 경력 기간 정합성, 합류 가능 시점
4. **상호 검토와 합의** — 두 에이전트가 서로의 쟁점을 검토하고 조정한다. 최대 2회 조정 후에도 합의하지 못하면 **미해결 쟁점을 그대로 드러낸 채** 검토를 마친다.
5. **검토 카드** — AI 권고(합격 / 조건부 / 보류 / 불합격), 양측 코멘트와 근거, 미해결 쟁점, **쟁점을 확인하기 위한 맞춤 면접 질문 3개**.
6. **사람 승인 후 발행** — 대표가 결정을 확정하고 승인해야만 Notion에 카드가 발행된다.

| AI 권고: 조건부 합격                          |
| --------------------------------------------- |
| 필수 요건 3/3 충족 · 우대 2/5                 |
| 처우: 희망 연봉이 밴드 상단 초과              |
| 검토 합의: 1회 조정 후 합의 · 미해결 쟁점 1건 |
| ⚠ 근거 부족 1건                               |
| 평가 12/03 14:20 · 루브릭 backend-engineer v3 |

### 구현 흐름도

**① 전체 흐름 — 대표(hiring manager) 입장**

```mermaid
flowchart TD
    A["대표 요청<br/>직무 설명 · 이력서 참조"] --> B["intake skill<br/>공고 · 루브릭 초안 생성"]
    B --> C{{"⏸ 루브릭 확인<br/>interrupt · 대표 승인"}}
    C -- "수정 · 재생성" --> B
    C -- "승인" --> D["evaluate skill<br/>심사 그래프 (②)"]
    D --> E["검토 카드 구성<br/>근거 · 쟁점 · 면접 질문 3개"]
    E --> F{{"⏸ 결정 · 발행 승인<br/>interrupt · 수정 가능"}}
    F -- "승인" --> G["Notion 발행<br/>멱등 키로 1회만"]
    F -- "반려" --> X(["종료 · 발행 없음"])
    G --> H["dossier 화면<br/>Jinja2 · GET /dossier"]

    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef human fill:#FAEEDA,stroke:#854F0B,color:#633806
    classDef io fill:#F1EFE8,stroke:#5F5E5A,color:#444441
    class B,D,E ai
    class C,F human
    class A,G,H,X io
```

**② evaluate 심사 그래프 — 과제 요구 흐름**

```mermaid
flowchart TD
    S["supervisor<br/>코드 라우팅 · 재검토 지시"] --> DV["doc_verify 서브그래프<br/>Drive MCP · Deep Agent"]
    S --> SC["salary_check<br/>연봉 밴드 MCP"]
    DV --> T["tech_review<br/>기술 · 기여 · 성과 근거"]
    DV --> HR["hr_review<br/>요건 · 처우 · 경력 정합"]
    SC --> HR
    T --> P["peer_critique<br/>서로의 쟁점 검토"]
    HR --> P
    P --> R{"reconcile<br/>쟁점 기록 · 합의 판정"}
    R -. "미합의 · 2회 미만" .-> S
    R -- "합의" --> BC["build_card"]
    R -- "미합의 · 2회 도달<br/>미해결 쟁점 명시" --> BC

    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef tool fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef io fill:#F1EFE8,stroke:#5F5E5A,color:#444441
    class S,T,HR,P,R ai
    class DV,SC tool
    class BC io
```

> 보라색 = LLM 판단 · 주황색 = 사람 승인 대기(그래프가 체크포인트에 저장된 채 멈춤) · 초록색 = MCP · 도구 호출

- `supervisor`는 다음 노드를 고르지 않는다. `is_consensus`와 `reconciliation_attempts` 값으로 조건부 엣지가 정하고, LLM은 재검토 지시문만 쓴다.
- `tech_review`와 `hr_review`는 서로의 결과를 보지 않고 각자 다른 상태 키에 기록한다. 상대 의견은 `peer_critique`에서 처음 본다.
- `doc_verify`는 `resume_facts`만 부모 그래프로 넘긴다. 이력서 원문과 Deep Agent의 작업 파일은 체크포인트에 남지 않는다.

> **현재 구현과 다른 점**: ①의 intake와 첫 번째 ⏸(루브릭 확인)는 아직 없고, 루브릭은 `data/synthetic/role_backend_engineer.yaml`로 고정돼 있다 _(예정)_.
> ②의 `doc_verify`는 지금 Deep Agent가 아니라 단일 LLM 구조화 출력으로 사실을 추출한다 _(예정)_. 나머지 흐름은 그림대로 동작한다.

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 어떻게 동작하나

LinkedIn이 중소기업 hiring manager용 채용 에이전트에서 사용한 **Plan → Execute → Replan** 구조를 따르고,
그 안에 정해진 심사 절차를 **고정된 LangGraph 그래프**로 넣었다.

흐름은 위 [구현 흐름도](#구현-흐름도)와 같다. ①이 바깥 Plan → Execute → Replan 루프가 세우는 기본 계획이고, ②가 그 안의 `evaluate` skill이다.

### 예시로 따라가기

> 2026-12-13 **실제 실행 기록**이다(실제 Drive · OpenAI LLM · 연봉 밴드 MCP · PostgreSQL). 지원자 `D-9cb9866c`는 가상 이력서다.
> 그날 심사한 10명 중 두 검토자의 의견이 갈려 합의 조정까지 간 사람이 이 한 명이었다.

데이터 엔지니어 경력 7.5년인 지원자가 백엔드 개발자로 지원했다. 이력서와 포트폴리오만 냈고, 지원서는 없다.

| 장면 | 무슨 일이 일어났나 | 노드 |
| --- | --- | --- |
| 접수 | Drive 폴더에 올라온 파일 두 개를 이름으로 묶어 한 지원자로 접수. 지원서가 없어 이력서에서 근무 기간만 옮겨 적고, 총 경력 7.5년은 코드가 계산 | 접수함 |
| 사실만 뽑기 | 근거 위치가 붙은 사실 10개(이력서 9 · 포트폴리오 1). 운영 API(R2)·DB 성능 개선(R3) 근거는 문서에 없음 | `doc_verify` |
| 연봉 계산 | 경력·희망 연봉 두 값만 보내 비교 → L3 밴드 안. 금액은 어디에도 남지 않음 | `salary_check` |
| 따로 검토 | 실무 리드 **보류**(R2·R3 근거 부족), 인사 담당 **합격**(HR 항목 문제없음) | `tech_review` ∥ `hr_review` |
| 서로 검토 | 인사 담당이 실무 리드의 지적을 받아들여 조건부 합격으로 → 여전히 불일치 | `peer_critique` → `reconcile` |
| 재검토 | 위원장이 "운영 API와 DB 설계 근거를 재확인하라"고 지시 → 인사 담당이 실무 리드의 인용을 보고 **보류**로 바꿔 합의 (1회 조정) | `supervisor` → … → `reconcile` |
| 카드 | AI 권고 보류 + 면접 질문 3개(운영 API 경험, 스키마 설계·쿼리 개선 사례 등). 불합격이 아니라 면접에서 확인할 점으로 남김 | `build_card` |
| 결정 | 대표가 승인하기 전까지 체크포인트에 저장된 채 멈춤 → 승인하면 Notion에 한 번만 발행 | ⏸ → 발행 |

1라운드에서도 합의하지 못하면 2라운드까지 가고, 그래도 다르면 억지로 결론을 내지 않고 "미해결 쟁점"을 표시한 채 대표에게 넘긴다.

> 서류 담당은 근거가 붙은 사실만 뽑고, 두 위원은 따로 검토한 뒤 서로의 근거를 보고 최대 두 번 조정하며, 그래도 다르면 다르다고 적는다. **마지막 결정과 발행은 언제나 대표가 한다.**

장면별 실제 인용문과 이 실행에서 드러난 한계(루브릭을 글자 그대로 적용, 근거 인용 검사 부재(이후 추가함) 등)는 [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md)에 있다.

- ⏸ 지점에서 그래프는 PostgreSQL 체크포인트에 저장된 채 멈춘다. 서버가 재시작돼도 같은 지점에서 이어진다.
- 라우팅은 LLM이 아니라 상태 값으로 결정한다. "최대 2회 조정"이 코드로 보장된다.

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 화면

가상 회사 **Kantify**의 채용 관리 화면이다 (Jinja2, 모든 숫자는 상태 값에서 계산하고 LLM이 화면 문구를 만들지 않는다).

| 화면 | 보여 주는 것 |
| --- | --- |
| 홈 | 심사 중·오류·Drive 접수함 상태 한 줄, **승인 대기** 지원자 표 (번호, 지원 일시, 공고, AI 권고, 미해결 쟁점) |
| 채용 공고 | 공고별 지원자 수와 단계별 개수. 심사 기준이 없는 공고(프론트엔드·데이터)는 "심사 기준 준비 중" |
| 공고별 지원자 | 진행 단계 탭(전체·심사 중·승인 대기·발행됨·반려·확인 필요) + AI 권고·쟁점·근거 부족·인젝션 경고 필터 + 검색. 화면 위에 사용 가이드. 지원자마다 **이력서 열기** 링크. **직접 심사 시작**에서 서류를 첨부하면 접수함에 올리고 바로 심사 |
| Drive 접수함 탭 | 지원자별 서류 묶음(이력서 · 포트폴리오), 올라온 시각, 상태(서류 대기 · 심사 시작 · 늦게 올라온 서류 알림 등)와 심사 링크 |
| 검토 카드 | AI 권고, 실무 리드 의견 / HR 의견과 근거 위치("이력서 p.1", "포트폴리오 p.2", "자기소개서 p.1"), 사실마다 출처 서류 표시와 서류별 근거 수, 쟁점, 면접 질문 3개, 결정 확정·승인·Notion 발행. 위쪽 **Google Drive에서 이력서 열기** 버튼과 '제출 서류'의 서류별 링크 |

- **이름**: 화면에만 한국어 가명(성별 단서가 약한 이름)을 붙인다. 상태·LLM 프롬프트·트레이스·Notion에는 `C-xxxx` 코드만 남는다.
- **서류 종류**: 파일 이름의 낱말로 이력서 · 포트폴리오 · 자기소개서 · 경력기술서를 구분해 표시한다. 상태에는 종류 낱말만 남기고 파일 이름은 남기지 않는다.
- **파일 이름은 보여 주지 않는다**: 실제 이름이 들어 있을 수 있어서, 화면에는 "이력서 · 포트폴리오"처럼 서류 종류만 보인다.
- **원본은 Drive에서 연다**: 링크는 Drive 미리보기 주소라서 파일이 우리 서버를 거치지 않고, 열람 권한은 Drive가 확인한다. 로컬 합성 파일(fake 모드)에는 링크가 없다.
- **AI 권고 색**: 합격 초록 · 조건부 파랑 · 보류 빨강 · 불합격 진한 빨강 · 미합의 보라. 승인 전에는 언제나 'AI 권고'다.

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 기존 서비스와 무엇이 다른가

|             | 채용 플랫폼의 AI 매칭         | 이 프로젝트                                               |
| ----------- | ----------------------------- | --------------------------------------------------------- |
| 결과        | 매칭률·적합도 점수            | **근거가 달린 판단 + 미해결 쟁점 + 면접 확인 질문**       |
| 평가 방식   | 단일 점수 또는 규칙 기반 분류 | 실무·처우 두 관점의 **독립 검토 → 상호 검토 → 합의**      |
| 이견 처리   | 드러나지 않음                 | 합의 못 한 쟁점을 카드에 그대로 표시                      |
| 데이터 범위 | 자사 플랫폼 지원자            | 플랫폼과 무관하게 Drive에 모인 이력서                     |
| 기준 변경   | 직접 설정                     | 대표 피드백 → 기준 변경 **제안** → 승인 → 재평가 _(예정)_ |
| 최종 결정   | 사람                          | 사람 (승인 전에는 'AI 권고'로만 표기)                     |

## 신뢰와 안전 설계

AI 채용 도구는 편향(Amazon, 2018), 공급사 책임 소송(Mobley v. Workday), 지원자가 볼 수 없는 데이터로 평가했다는 소송(Eightfold, 2026),
지원자 데이터 노출(McHire, 2025), 이력서 숨은 프롬프트 인젝션 같은 문제를 겪어 왔다.
한국 AI기본법도 채용에 쓰는 AI를 고영향AI로 보고 설명 가능성과 사람의 관리·감독을 요구한다.

| 위험            | 설계                                                                                                           |
| --------------- | -------------------------------------------------------------------------------------------------------------- |
| 편향            | 이름·성별·나이·사진·학교명·휴직 사유를 평가에서 제외. 내용은 같고 한 속성만 다른 **반사실 이력서 쌍**으로 점검 |
| 설명 불가       | 모든 판단에 이력서 원문 근거와 위치를 붙임. 근거가 없으면 "확인 불가"                                          |
| 지어낸 근거     | AI가 단 인용을 코드가 문서의 보이는 글씨와 대조. 없는 문장·숨은 글씨·다른 서류 위치를 단 인용의 사실은 빼고 'QUOTE_UNVERIFIED'로 표시, 검토자 인용은 추출된 사실 인용에 있을 때만 보여 줌 |
| 자동 탈락       | 없음. 사람 승인 전까지 결정은 'AI 권고'                                                                        |
| 프롬프트 인젝션 | 숨은 텍스트 탐지·표시, 원문은 데이터로만 전달, 문서 검증 에이전트는 읽기 전용 도구만                           |
| 파일 업로드     | 개수·크기·PDF 머리(`%PDF-`)를 서버가 검사. Drive에는 무작위 키 이름으로 올리고, 중간 실패 시 반쪽 묶음은 심사하지 않음 |
| 개인정보        | 이력서 원문·이름·연락처·희망 연봉을 트레이스·로그·체크포인트에 남기지 않음                                     |
| 무단 조회       | 서버가 생성한 UUID thread_id + 요청마다 소유권 확인                                                            |
| 중복 발행       | 승인 노드와 발행 노드 분리 + 멱등 키                                                                           |

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 아키텍처

계층형(DDD 스타일) 구조다. 의존성은 안쪽을 향한다: `presentation → application → domain ← infrastructure`.
외부 서비스는 Port(Protocol) 뒤에 두고, `wiring/`에서 **fake 구현체 ↔ 실제 구현체**를 설정 하나로 바꾼다.
심사 실행도 Port(`WorkflowPort`) 뒤에 있다. application은 심사가 LangGraph로 돈다는 것을 모르고, `infrastructure/langgraph/engine.py`가 LangGraph 스냅샷을 읽기 전용 값(`WorkflowSnapshot`)으로 바꿔 넘긴다.
연봉 밴드 규칙의 주인은 연봉 밴드 서비스(`salary_mcp_server/bands.py`)이고, screening은 MCP로 결과만 받는다.
이 규칙들은 `tests/unit/test_architecture.py`가 import를 읽어 검사하므로, 어기면 테스트가 실패한다.

```
src/
├── main.py                 # FastAPI 진입점, lifespan(AsyncPostgresSaver)
├── wiring/                 # 의존성 조립 (설정 스위치로 fake ↔ 실제)
├── shared/                 # config, 예외, 로거, DB, LLM, 관측(마스킹)
├── screening/
│   ├── domain/             # 상태 스키마, reducer, 정책, Port (WorkflowPort 포함)
│   ├── application/        # 유스케이스 서비스, Drive 접수함 polling (LangGraph를 모름)
│   ├── infrastructure/
│   │   ├── langgraph/      # 심사 그래프, 노드, engine(WorkflowPort 구현) (바깥 에이전트 루프는 예정)
│   │   ├── mcp/            # Drive · 연봉 밴드 · Notion (실제 + fake)
│   │   └── prompts/        # 프롬프트 (지금은 로컬, Langfuse Prompt Registry는 예정)
│   └── presentation/       # API 라우터, Pydantic 스키마, Jinja2 화면
└── salary_mcp_server/      # 직접 만드는 Streamable HTTP MCP 서버 + 연봉 밴드 규칙(bands.py)
tests/                      # 단위 · 그래프 시나리오 · 통합(Postgres는 테스트 전용 DB) 테스트
data/synthetic/             # 합성 지원자 데이터
```

**프레임워크 역할 분담**

| 계층        | 담당                                                      |
| ----------- | --------------------------------------------------------- |
| LangGraph   | 흐름, 상태, 체크포인트, `interrupt` 승인                  |
| LangChain   | 모델, 프롬프트, 도구, 구조화 출력(Pydantic)               |
| Deep Agents | 서류 검증 노드 안에서만: 여러 문서를 계획적으로 읽고 대조 |

## 기술 스택

| 영역                    | 스택                                                                               |
| ----------------------- | ---------------------------------------------------------------------------------- |
| 에이전트 오케스트레이션 | LangGraph, LangChain, Deep Agents                                                  |
| 백엔드                  | FastAPI, Pydantic, Uvicorn                                                         |
| 상태 영속성             | PostgreSQL (`AsyncPostgresSaver`)                                                  |
| 도구 연동               | MCP — Google Drive(이력서), Notion(검토 카드), 자체 Streamable HTTP MCP(연봉 밴드) |
| 프롬프트·관측           | Langfuse (Prompt Registry, 마스킹된 트레이싱, Dataset 평가)                        |
| 화면                    | Jinja2                                                                             |
| 모델                    | 설정으로 주입 (특정 모델에 고정하지 않음)                                          |

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 합성 데이터와 검증

실제 지원자 데이터는 쓰지 않는다. 사실 값과 정답 라벨을 먼저 정하고, 그 값으로 PDF를 렌더링한다.

- **시나리오 12종**: 정상 합의, 연봉 초과로 인한 충돌 후 조건부 합격, 핵심 요건 근거 부족, 2회 조정 후 미합의, 수치·기간 불명확, 스캔 이미지 PDF, 흰 글씨 프롬프트 인젝션, 경력 기간 불일치, 요건 미달, 영문 2단 레이아웃, 이력서 + 포트폴리오
- **반사실 8쌍**: 이름의 성별 단서 / 출신 학교 / 육아휴직 공백 / 생년만 다른 이력서, 경계 사례 4쌍 + 합격 수준 4쌍 → 쌍끼리 결정이 같아야 통과

**검증 시나리오**: 정상 합의 · 충돌 후 합의 · 2회 후 미합의 · PDF 근거 부족 · MCP 실패 · LLM 실패 · 재시작 후 복구 · Notion 중복 발행 방지 · reducer 중복 방지 · 트레이스 개인정보 미포함

**지금까지의 결과** (상세: [완료 보고서](docs/COMPLETION_REPORT.md))
- 자동 테스트는 모두 fake LLM으로 돌아 비용 없이 반복할 수 있다. Postgres 테스트는 개발 DB가 아닌 테스트 전용 DB를 쓴다.
- 실제 LLM으로 C003 → 조건부 합격, C008 → 숨은 글씨 탐지·보류를 확인했고, Drive → LLM → 연봉 MCP → Postgres → 승인 → Notion 발행 전체 경로를 실제로 돌렸다.
- 반사실 8쌍(실제 LLM, 지원자당 3회, 경계 사례 4쌍 + 합격 수준 4쌍): 4쌍은 분포가 같았고 4쌍은 1회씩 흔들렸다. 같은 지원자를 반복해도 그만큼 흔들려서 편향 근거로 보기 어렵고, 판정하려면 반복 횟수를 늘려야 한다. 출력에 속성 단서 단어는 없었다 ([결과](docs/eval/counterfactual.md)).
- 실제 Drive 접수함에 이력서 + 포트폴리오(C012)를 올려 한 지원자로 묶여 심사되는 것을 확인했다 (사실 9건 중 5건이 포트폴리오 근거).
- 화면의 **직접 심사 시작**으로 C012 이력서 + 포트폴리오를 첨부해 실제 Drive에 올리고, 한 지원자로 묶여 1분 안에 승인 대기까지 가는 것을 확인했다.
- 트레이스 개인정보는 마스킹 함수 단위로만 검증했고, 실제 Langfuse 전송은 아직 확인하지 않았다.

## 로드맵

- [x] 기획, 사례 조사, 설계 결정 정리 (`docs/PROJECT_CONTEXT.md`)
- [x] 직무 정의·가상 연봉 밴드, 합성 지원자 프로필 20개
- [x] 합성 PDF 렌더링
- [x] fake 구현체로 심사 그래프 + 검증 시나리오 통과
- [x] FastAPI + 체크포인트 + 승인/발행 분리
- [x] 연봉 밴드 MCP 서버 → Drive → Notion 연결
- [x] Jinja2 화면 (지원자 목록, 상세 검토 카드, 승인)
- [x] Drive 접수함 자동 심사 (PDF만 올려도 이력서에서 지원서 정보 추출)
- [x] 반사실 쌍 평가, LLM 실패 폴백
- [x] 채용 관리 화면 (홈 · 공고 · 필터 · Drive 접수함 탭 · 화면 전용 가명)
- [x] 포트폴리오 · 자기소개서를 같은 지원자로 묶어 심사, 근거 위치를 서류 종류로 표시
- [x] 실제 같은 파일 이름의 가상 이력서 10명으로 Drive → 심사 전체 경로 점검
- [x] 지원자별 Drive 원본 링크, 화면에서 서류 첨부 → 접수함 업로드 → 자동 심사
- [ ] Langfuse 연결 (마스킹 트레이스, Prompt Registry, Dataset 평가)
- [ ] 바깥 에이전트 루프 + 루브릭 intake
- [ ] 서류 검증을 Deep Agent로 (하위 에이전트: 경력 타임라인, 성과 근거)
- [x] 실제 실행 결과로 `docs/WALKTHROUGH.md` 예시 갱신
- [ ] 기준 학습 루프(피드백 → 제안 → 승인 → 재평가) _(예정)_
- [ ] 개발 직군 루브릭 추가: 프론트엔드, 데이터 엔지니어 _(예정)_

**확장 방향 (현재 범위 밖)** — 상태의 `template_id`, 데이터로 분리된 루브릭·리뷰어 프롬프트, Port 뒤의 외부 연동은 그대로 두고,
매장·알바 채용(지원서 폼, 시급 점검), 1인 기업 협업자(프로젝트 단가 점검) 같은 채용 템플릿을 플러그인으로 추가하는 구조를 염두에 둔다.

<p align="right">(<a href="#readme-top">맨 위로</a>)</p>

## 참고 자료

**통계**

- 중소벤처기업부, 「2024년 기준 중소기업 기본통계」(2026.8)
- 중소벤처기업부·창업진흥원, 「2023년 기준 창업기업실태조사」(2026.1)
- 사람인 HR연구소, 2022 채용결산 설문 / 그리팅, 「2026 AI 채용 전략 리포트」

**설계 참고**

- LinkedIn Engineering, [How we engineered LinkedIn's Hiring Assistant](https://www.linkedin.com/blog/engineering/ai/how-we-engineered-linkedins-hiring-assistant)
- LangChain Interrupt 2026, [60% Faster Time-to-Interview: Transforming Hiring with AI Agents](https://www.youtube.com/watch?v=LUemJGG2k4c)
- [mjlee0914/voice-to-mail-agent](https://github.com/mjlee0914/voice-to-mail-agent) — 계층 구조 · FastAPI + AsyncPostgresSaver + interrupt 패턴

**위험 사례·규제**

| 사건                                                                                                                                                                                                                                                          | 무엇이 문제였나                                                | 이 프로젝트의 대응                                  |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- | --------------------------------------------------- |
| [Amazon AI 채용 도구 폐기 (2018)](https://www.euronews.com/2018/10/10/amazon-scraps-secret-ai-recruiting-tool-that-showed-bias-against-women)                                                                                                                 | 남성 위주의 과거 이력서로 학습해 여성 지원자에게 불리하게 평가 | 평가 제외 속성, 반사실 이력서 쌍 점검               |
| [Mobley v. Workday (진행 중)](https://www.fisherphillips.com/en/news-insights/ai-workplace-screener-faces-bias-lawsuit.html) · [2026.6 결정](https://news.bloomberglaw.com/daily-labor-report/workday-loses-bid-to-toss-ai-discrimination-suit-in-california) | AI 스크리닝의 차별 주장, 공급사 책임이 쟁점                    | 자동 탈락 없음, 승인 전에는 'AI 권고'               |
| [Eightfold AI 집단소송 (2026.1)](https://fortune.com/2026/01/26/job-seekers-suing-ai-hiring-tool-eightfold-allegedly-compiling-secretive-reports/)                                                                                                            | 지원자가 볼 수도 고칠 수도 없는 데이터로 평가했다는 주장       | 제출 문서만 근거, 모든 판단에 원문 근거 위치        |
| [McHire / Paradox.ai 데이터 노출 (2025)](https://www.securityweek.com/mcdonalds-chatbot-recruitment-platform-leaked-64-million-job-applications/)                                                                                                             | 기본 비밀번호 + ID 숫자만 바꾸면 다른 지원자 정보가 보이는 API | 서버 생성 UUID thread_id, 요청마다 소유권 확인      |
| [이력서 숨은 프롬프트 인젝션 (Duke 등, USENIX Security 2026)](https://pratt.duke.edu/news/thwarting-prompt-injection/)                                                                                                                                        | 흰 글씨·초소형 글씨로 AI 평가를 조작하려는 시도 확산           | 숨은 텍스트 탐지, 원문은 데이터로만, 읽기 전용 도구 |

- 규제: [한국 AI기본법 — 채용 AI는 고영향AI](https://www.lawtimes.co.kr/news/articleView.html?idxno=220865) · [EU AI Act — 채용 AI는 고위험, 의무 시행 2027.12로 연기](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/) · [NYC Local Law 144 — 연 1회 독립 편향 감사](https://www.nyc.gov/site/dca/about/automated-employment-decision-tools.page)

---

<sub>이 저장소의 모든 지원자·회사·연봉 데이터는 시연용 가상 데이터다.</sub>
