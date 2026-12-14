<a id="readme-top"></a>

<p align="right"><a href="README.md">한국어</a> | <strong>English</strong></p>

![Status](https://img.shields.io/badge/status-demo%20(MVP)-blue)
![Python](https://img.shields.io/badge/python-3.13%2B-3776AB?logo=python&logoColor=white&labelColor=3776AB)
![LangGraph](https://img.shields.io/badge/LangGraph-1C3C3C?logo=langchain&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)

<p align="center">
  <img src="docs/demo.gif" alt="Demo: home → applicants for a job → attach and submit files → Drive inbox → automatically screened review card with Drive links" width="900" />
  <br />
  <sub>A fictional resume and portfolio attached and submitted on the page go to the Drive inbox, and a real LLM screens them in about 40 seconds into a review card whose quotes passed the evidence check. Names are display-only pseudonyms.</sub>
</p>

<div align="center">
  <h3 align="center">recruiting-agent</h3>
  <p align="center">
    A resume screening and interview guide agent for small IT startups without an HR team
    <br />
    Cross-review from a technical and a compensation perspective → consensus → an evidence-backed review card
  </p>
</div>

> **Demo (MVP) stage.** The screening graph, human approval, Notion publishing, automatic Drive intake, and the web pages run with real integrations.
> Parts marked _(planned)_ (outer agent loop and intake, Deep Agent document verification, Langfuse connection) are not implemented yet.
> All demos use **synthetic (fictional) applicant data**. Implementation and test details are in [docs/COMPLETION_REPORT.md](docs/COMPLETION_REPORT.md) (Korean).

## Quick start

```bash
uv sync
uv run pytest -q                      # all tests with fake implementations, no external services
uv run uvicorn src.main:app           # run the app in fake mode (no DB or keys needed)
# open http://127.0.0.1:8000/demo/login?user=demo  (demo login, not real auth)
```

Switch each external service to its real implementation with a setting:
`LLM_BACKEND=openai` (model ID from `LLM_MODEL`), `RESUME_SOURCE=drive` (Google's Drive MCP, `drive.readonly` + `drive.file` for in-app uploads),
`SALARY_BACKEND=mcp` (our Streamable HTTP MCP server), `CARD_PUBLISHER=notion` (Notion's MCP server), `DATABASE_URL` (PostgreSQL checkpoints).

**Automatic Drive intake**: with `RESUME_SOURCE=drive` and `DRIVE_INBOX_FOLDER_ID`, the app checks the folder every 60 seconds.
Uploading just a resume PDF starts screening; if a same-named application JSON exists (`C001.pdf` + `C001.json`), its fields take priority.
Files whose names match after removing words like "resume", "CV", "portfolio", "backend", a year or "v2" (e.g. `Jane_Doe_resume.pdf` + `Jane_Doe_portfolio.pdf`) are **grouped as one applicant** and screened once.
The app waits 30 seconds so split uploads are read together; documents that arrive after screening starts are not screened separately and are flagged on the page.
Only the start is automatic. Confirming the decision and publishing to Notion always need human approval.

**Attach on the page**: under **Start screening** on a job page, attach a resume PDF and up to four extra documents. The app uploads them to the inbox folder and checks it right away.
In Drive they are named with a random key and the document type only (`web1a2b3c4d_이력서.pdf`); the original file name is not kept.
Writing to Drive needs the OAuth `drive.file` scope (write access to files this app creates). If you logged in with `drive.readonly` only, run `scripts/google_oauth_login.py` again.

<details>
  <summary>Table of contents</summary>
  <ol>
    <li><a href="#why-this-project">Why this project</a></li>
    <li><a href="#who-its-for">Who it's for</a></li>
    <li><a href="#what-it-does">What it does</a></li>
    <li><a href="#how-it-works">How it works</a></li>
    <li><a href="#web-pages">Web pages</a></li>
    <li><a href="#how-it-differs-from-existing-services">How it differs from existing services</a></li>
    <li><a href="#trust-and-safety-by-design">Trust and safety by design</a></li>
    <li><a href="#architecture">Architecture</a></li>
    <li><a href="#tech-stack">Tech stack</a></li>
    <li><a href="#synthetic-data-and-verification">Synthetic data and verification</a></li>
    <li><a href="#roadmap">Roadmap</a></li>
    <li><a href="#references">References</a></li>
  </ol>
</details>

---

## Why this project

Of Korea's roughly 8.5 million small and medium enterprises, **about 1.82 million have 2–99 people**, and **1.6 million of those have 9 or fewer**.[^sme]
Startups up to 7 years old average 1.7 people; even technology-based startups average 2.6.[^startup]

Companies this size rarely have a dedicated HR function. One survey found that 4 in 10 SMEs have no HR team and leave HR to staff in general administration,
and that more than half of the people handling hiring have never been trained for it.[^hrteam]
In even smaller companies, the founder often does the hiring personally.

That makes these problems likely _(working hypotheses)_:

- Resumes get skimmed on gut feeling, without clear criteria
- A candidate looks technically strong, but nobody checks whether the salary expectation or the stated career length holds up
- The interview starts without a clear idea of what to ask
- Resumes are polished with generative AI, so the writing alone says little about real ability
  (an estimated 64.4% of cover letters submitted in Korea in 2025 were written with generative AI)[^aicv]

SMEs and startups are more likely than large companies to fall short of their hiring plans.[^saramin]
The smaller the company, **the longer a single bad hire hurts.**

> This project is a **"virtual HR partner"** for small companies.
> People make the decisions; the AI organizes the evidence and what still needs checking.

### Why start with developer hiring at IT startups

The problem spans all 1.82 million small companies, but the first target is narrowed to **where judgment is hardest and a bad hire costs the most**.

| Criterion | Developer hiring at IT startups | Store / part-time hiring | Solo founder hiring a collaborator |
|---|---|---|---|
| Application material | Long resumes and portfolios with much to verify | Short application forms | Mostly portfolios |
| Difficulty of judgment | High (technical evidence, whether achievements are real) | Low (mostly about availability) | Medium |
| Cost of a bad hire | High | Relatively low | High |
| Existing alternatives | Practically none without an HR team | Part-time job platforms already offer this | Freelance platforms |
| Everyday tools | Already use Google Drive and Notion | Rarely | Sometimes |
| Risk of drifting into personality judgments | Low | Medium | High ("collaboration style") |

Developer hiring is where cross-review and consensus make the biggest difference.
Expansion to other roles stays in the [roadmap](#roadmap) as a future direction; for now the focus is depth in this one area.

[^sme]: Ministry of SMEs and Startups (Korea), *2024 SME Basic Statistics* (Aug 2026), Table 14, SMEs by number of workers — 2–9 people: 1,603,998; 10–99 people: 219,769 (1.82 million is the sum of the two). [Press release PDF (Korean)](https://startuprecipe.co.kr/wp-content/uploads/2026/08/260901_korea_000000999293535.pdf) · [Yonhap coverage (Korean)](https://www.hankyung.com/article/202608313586Y)

[^startup]: Ministry of SMEs and Startups & Korea Institute of Startup and Entrepreneurship Development, *2023 Startup Survey* (Jan 2026). [Coverage (Korean)](https://news.mtn.co.kr/news-detail/2026011916053162720/share-modal)

[^hrteam]: Incruit survey of 149 SMEs (publication year not confirmed; small sample, for reference only). [Coverage (Korean)](https://www.newswire.co.kr/newsRead.php?no=103737) · See also: JobKorea (2010), 79.0% of SME HR staff handle two or more roles [Coverage (Korean)](https://www.hankyung.com/amp/201006149063i)

[^aicv]: Muhayu & Monster, *2026 AI Hiring Trend Report*. [Electronic Times coverage (Korean)](https://www.etnews.com/20260109000170)

[^saramin]: Saramin HR Lab, 2022 hiring review survey (365 companies) — share filling less than 50% of planned hires: large companies 15.8%, mid-sized 16.7%, SMEs 34.9%, startups 23.4%. [Munhwa Ilbo coverage (Korean)](https://www.munhwa.com/article/11335499)

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Who it's for

| User | Situation |
|---|---|
| **Founders / CTOs / hiring managers at 5–30 person IT startups without an HR team** | Hiring 1–2 experienced developers from a handful to a few dozen applicants. They may know the tech, but nobody has time to check compensation and career history |
| **Non-technical founders / staff who handle hiring on the side** | Need to hire a developer but find it hard to judge technical level |

The first demo role is "backend developer (2–6 years of experience) at a 14-person e-commerce startup".
Next, rubrics for frontend and data engineering roles will be added within the same developer track,
to show that **new roles can be added with rubrics and reviewer prompts alone, without changing the graph code** _(planned)_.

## What it does

1. **Set the criteria** — Say "I want to hire a backend developer" and it drafts a rubric with required and preferred qualifications and a salary band; the founder reviews, edits, and confirms it.
2. **Extract facts and evidence from resumes** — From resume and portfolio PDFs dropped into the Google Drive inbox or attached on the page, it separates *verified experience and achievements* from *information not in the documents*. Every fact carries its location in the source.
3. **Two independent reviews**
   - **Tech lead agent**: technical skills, project contributions, evidence of results
   - **HR agent**: required qualifications, expected salary vs. salary band, consistency of career dates, start date
4. **Peer review and consensus** — The two agents review each other's issues and reconcile. If they still disagree after up to 2 rounds, the review ends **with the unresolved issues shown as they are**.
5. **Review card** — AI recommendation (pass / conditional / hold / reject), both reviewers' comments with evidence, unresolved issues, and **three tailored interview questions that target those issues**.
6. **Published only after human approval** — The card is published to Notion only after the founder confirms the decision and approves.

```
┌──────────────────────────────────────────────────────┐
│ AI recommendation: conditional pass                  │
│ Required 3/3 met · Preferred 2/5                     │
│ Compensation: expected salary above band maximum     │
│ Review: consensus after 1 round · 1 open issue       │
│ ⚠ 1 item with insufficient evidence                  │
│ Evaluated 12/03 14:20 · rubric backend-engineer v3   │
└──────────────────────────────────────────────────────┘
```

### Implementation flow

**① Overall flow — from the founder's (hiring manager's) side**

```mermaid
flowchart TD
    A["Founder request<br/>role description · resume refs"] --> B["intake skill<br/>job post · rubric draft"]
    B --> C{{"⏸ Rubric review<br/>interrupt · founder approval"}}
    C -- "edit · regenerate" --> B
    C -- "approve" --> D["evaluate skill<br/>screening graph (②)"]
    D --> E["Build review card<br/>evidence · issues · 3 questions"]
    E --> F{{"⏸ Decision · publish approval<br/>interrupt · editable"}}
    F -- "approve" --> G["Publish to Notion<br/>once, via idempotency key"]
    F -- "reject" --> X(["End · nothing published"])
    G --> H["Dossier page<br/>Jinja2 · GET /dossier"]

    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef human fill:#FAEEDA,stroke:#854F0B,color:#633806
    classDef io fill:#F1EFE8,stroke:#5F5E5A,color:#444441
    class B,D,E ai
    class C,F human
    class A,G,H,X io
```

**② evaluate screening graph — the flow required by the assignment**

```mermaid
flowchart TD
    S["supervisor<br/>code routing · re-review instructions"] --> DV["doc_verify subgraph<br/>Drive MCP · Deep Agent"]
    S --> SC["salary_check<br/>salary band MCP"]
    DV --> T["tech_review<br/>skills · contribution · evidence"]
    DV --> HR["hr_review<br/>requirements · pay · career dates"]
    SC --> HR
    T --> P["peer_critique<br/>review each other's issues"]
    HR --> P
    P --> R{"reconcile<br/>log issues · judge consensus"}
    R -. "no consensus · under 2 rounds" .-> S
    R -- "consensus" --> BC["build_card"]
    R -- "no consensus · 2 rounds reached<br/>open issues stated" --> BC

    classDef ai fill:#EEEDFE,stroke:#534AB7,color:#3C3489
    classDef tool fill:#E1F5EE,stroke:#0F6E56,color:#085041
    classDef io fill:#F1EFE8,stroke:#5F5E5A,color:#444441
    class S,T,HR,P,R ai
    class DV,SC tool
    class BC io
```

> Purple = LLM judgment · Orange = waiting for human approval (the graph pauses with its state saved in a checkpoint) · Green = MCP / tool calls

- `supervisor` does not choose the next node. Conditional edges decide based on `is_consensus` and `reconciliation_attempts`; the LLM only writes re-review instructions.
- `tech_review` and `hr_review` don't see each other's results and write to separate state keys. Each sees the other's opinion for the first time in `peer_critique`.
- `doc_verify` passes only `resume_facts` to the parent graph. The raw resume and the Deep Agent's working files never land in a checkpoint.

> **Differences from the current code**: intake and the first ⏸ (rubric confirmation) in ① are not built yet; the rubric is fixed in `data/synthetic/role_backend_engineer.yaml` _(planned)_.
> In ②, `doc_verify` currently extracts facts with a single structured LLM call rather than a Deep Agent _(planned)_. The rest of the flow works as drawn.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## How it works

It follows the **Plan → Execute → Replan** structure LinkedIn used in its hiring agent for small-business hiring managers,
with the fixed screening procedure placed inside it as a **fixed LangGraph graph**.

The flow is the [implementation flow](#implementation-flow) above. ① is the default plan made by the outer Plan → Execute → Replan loop, and ② is the `evaluate` skill inside it.

### Walkthrough

> A **real run** on 2026-12-13 (real Drive, OpenAI LLM, salary band MCP, PostgreSQL). Applicant `D-9cb9866c` is a fictional resume.
> Of the 10 applicants screened that day, this was the only one where the two reviewers disagreed and went through reconciliation.

An applicant with 7.5 years as a data engineer applied for the backend developer role, sending only a resume and a portfolio, with no application form.

| Scene | What happened | Node |
|---|---|---|
| Intake | Two files in the Drive folder are grouped by name into one applicant. With no form, only employment periods are copied from the resume; code computes the 7.5 years | Inbox |
| Facts only | 10 facts with source locations (resume 9, portfolio 1). No evidence in the documents for running APIs in production (R2) or DB performance work (R3) | `doc_verify` |
| Salary check | Only experience and expected salary are sent → inside band L3. The amount is stored nowhere | `salary_check` |
| Separate reviews | Tech lead: **hold** (weak evidence for R2, R3). HR: **pass** (no issues on HR items) | `tech_review` ∥ `hr_review` |
| Cross-review | HR accepts the tech lead's concern and moves to conditional pass → still no agreement | `peer_critique` → `reconcile` |
| Re-review | The supervisor asks both to recheck evidence for production APIs and DB design → after reading the tech lead's quotes, HR moves to **hold** and they agree (1 round) | `supervisor` → … → `reconcile` |
| Card | AI recommendation: hold, with 3 interview questions (production API experience, schema design and query tuning, …). Not a rejection: open points to check in the interview | `build_card` |
| Decision | Paused in a checkpoint until the founder approves → on approval, published to Notion exactly once | ⏸ → publish |

Without agreement in round 1 it goes to round 2; if they still disagree, it does not force a conclusion and hands the case to the founder marked with "unresolved issues".

> The document reviewer extracts only facts with evidence; the two reviewers work separately, read each other's evidence and reconcile up to twice, and if they still disagree, they say so. **The final decision and publishing always belong to the founder.**

Quotes for every scene and the limits this run exposed (literal rubric reading, no check on evidence quotes (added since), …) are in [docs/WALKTHROUGH.md](docs/WALKTHROUGH.md) (Korean).

- At each ⏸ point the graph pauses with its state saved in a PostgreSQL checkpoint. If the server restarts, it resumes from the same point.
- Routing is decided by state values, not by the LLM, so "at most 2 reconciliation rounds" is guaranteed in code.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Web pages

A recruiting admin for the fictional company **Kantify** (Jinja2). Every number is computed from graph state; the LLM never writes page copy.

| Page | What it shows |
| --- | --- |
| Home | One status line (screening, errors, Drive inbox) and the **awaiting approval** table (no., applied at, job, AI recommendation, open issues) |
| Jobs | Applicant counts per job and stage. Jobs without a rubric (frontend, data) show "rubric in preparation" |
| Applicants per job | Stage tabs (all, screening, awaiting approval, published, rejected, needs attention), filters for AI recommendation, issues, missing evidence and injection warnings, and search. Usage guide at the top. An **open resume** link per applicant. **Start screening** takes attached files, uploads them to the inbox and screens them right away |
| Drive inbox tab | Document bundles per applicant (resume, portfolio), upload time, state (waiting, started, late documents) and a link to the screening |
| Review card | AI recommendation, tech lead and HR opinions with evidence locations ("resume p.1", "portfolio p.2", "cover letter p.1"), the source document of each fact and evidence counts per document, issues, 3 interview questions, confirm, approve and publish to Notion. An **open resume in Google Drive** button at the top and a link per document under submitted documents |

- **Names**: only the pages show Korean pseudonyms (chosen to carry weak gender cues). State, LLM prompts, traces and Notion keep only the `C-xxxx` code.
- **Document types**: words in the file name tell the resume, portfolio, cover letter and career description apart. State keeps only the type word, never the file name.
- **File names are never shown**: they often contain the applicant's real name, so pages list only document types.
- **Originals open in Drive**: links point to the Drive preview, so files never pass through our server and Drive checks who may open them. Local synthetic files (fake mode) have no links.
- **Recommendation colors**: pass green, conditional blue, hold red, reject dark red, unresolved purple. Until approved, it is always an "AI recommendation".

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## How it differs from existing services

|                        | AI matching on job platforms          | This project                                                          |
| ---------------------- | ------------------------------------- | --------------------------------------------------------------------- |
| Output                 | Match or fit score                    | **Evidence-backed judgments + unresolved issues + interview questions** |
| Evaluation method      | Single score or rule-based filtering  | Two perspectives: **independent review → peer review → consensus**    |
| Disagreements          | Hidden                                | Unresolved issues shown on the card                                   |
| Data scope             | Applicants on that platform           | Resumes collected in Drive, regardless of platform                    |
| Changing criteria      | Configured manually                   | Founder feedback → **suggested** criteria change → approval → re-evaluation _(planned)_ |
| Final decision         | Human                                 | Human (labeled "AI recommendation" until approved)                    |

## Trust and safety by design

AI hiring tools have run into bias (Amazon, 2018), lawsuits over vendor liability (Mobley v. Workday), lawsuits over evaluating applicants with data they can't see (Eightfold, 2026),
exposure of applicant data (McHire, 2025), and hidden prompt injection in resumes.
Korea's AI Basic Act also treats AI used in hiring as high-impact AI and requires explainability and human oversight.

| Risk                | Design                                                                                                              |
| ------------------- | ------------------------------------------------------------------------------------------------------------------- |
| Bias                | Name, gender, age, photo, school name, and reasons for leave are excluded from evaluation. Checked with **counterfactual resume pairs** that differ in only one attribute |
| No explanation      | Every judgment carries the source text and its location in the resume. No evidence means "cannot verify"            |
| Made-up evidence    | Code matches every AI quote against the document's visible text. Facts quoting text that isn't there, hidden text, or the wrong document are dropped and flagged `QUOTE_UNVERIFIED`; reviewer quotes are shown only if they come from an extracted fact |
| Automatic rejection | None. Until a human approves, the decision is only an "AI recommendation"                                           |
| Prompt injection    | Hidden text is detected and flagged, the raw text is passed only as data, and the document agent gets read-only tools |
| File upload         | The server checks count, size and the PDF header (`%PDF-`). Files go to Drive under a random key, and a half-uploaded batch is never screened |
| Personal data       | Raw resumes, names, contact details, and expected salaries never go into traces, logs, or checkpoints               |
| Unauthorized access | Server-generated UUID thread_id + an ownership check on every request                                               |
| Duplicate publishing | Approval node separated from publishing node + idempotency key                                                     |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Architecture

A layered (DDD-style) structure. Dependencies point inward: `presentation → application → domain ← infrastructure`.
External services sit behind Ports (Protocols), and `wiring/` switches between **fake and real implementations** with a single setting.
Running a screening also sits behind a Port (`WorkflowPort`): the application layer does not know the graph runs on LangGraph; `infrastructure/langgraph/engine.py` turns LangGraph snapshots into a read-only value (`WorkflowSnapshot`).
The salary band rules belong to the salary band service (`salary_mcp_server/bands.py`); screening only receives the result over MCP.
`tests/unit/test_architecture.py` reads the imports and fails if any of these rules is broken.

```
src/
├── main.py                 # FastAPI entry point, lifespan (AsyncPostgresSaver)
├── wiring/                 # dependency assembly (settings switch fake ↔ real)
├── shared/                 # config, exceptions, logger, DB, LLM, observability (masking)
├── screening/
│   ├── domain/             # state schema, reducers, policies, Ports (incl. WorkflowPort)
│   ├── application/        # use-case services, Drive inbox polling (unaware of LangGraph)
│   ├── infrastructure/
│   │   ├── langgraph/      # screening graph, nodes, engine (WorkflowPort implementation) (outer agent loop planned)
│   │   ├── mcp/            # Drive · salary band · Notion (real + fake)
│   │   └── prompts/        # prompts (local for now, Langfuse Prompt Registry planned)
│   └── presentation/       # API routers, Pydantic schemas, Jinja2 pages
└── salary_mcp_server/      # our own Streamable HTTP MCP server + salary band rules (bands.py)
tests/                      # unit and graph scenario tests
data/synthetic/             # synthetic applicant data
```

**Division of work between frameworks**

| Layer       | Responsibility                                                         |
| ----------- | ---------------------------------------------------------------------- |
| LangGraph   | Flow, state, checkpoints, `interrupt` approvals                        |
| LangChain   | Models, prompts, tools, structured output (Pydantic)                   |
| Deep Agents | Only inside the document verification node: reads and cross-checks multiple documents in a planned way |

## Tech stack

| Area                    | Stack                                                                                              |
| ----------------------- | -------------------------------------------------------------------------------------------------- |
| Agent orchestration     | LangGraph, LangChain, Deep Agents                                                                  |
| Backend                 | FastAPI, Pydantic, Uvicorn                                                                         |
| State persistence       | PostgreSQL (`AsyncPostgresSaver`)                                                                  |
| Tool integration        | MCP — Google Drive (resumes), Notion (review cards), our own Streamable HTTP MCP (salary bands)    |
| Prompts & observability | Langfuse (Prompt Registry, masked tracing, Dataset evaluation)                                     |
| UI                      | Jinja2                                                                                             |
| Models                  | Injected through configuration (not tied to a specific model)                                      |

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## Synthetic data and verification

No real applicant data is used. Facts and ground-truth labels are defined first, and the PDFs are rendered from those values.

- **12 scenarios**: normal consensus, conflict over salary leading to a conditional pass, weak evidence for a core requirement, no consensus after 2 rounds, vague numbers and dates, scanned-image PDF, white-text prompt injection, inconsistent career dates, below requirements, English two-column layout, resume + portfolio
- **8 counterfactual pairs**: resumes that differ only in a gender cue in the name / school / parental-leave gap / birth year, 4 borderline pairs + 4 pass-level pairs → each pair must receive the same decision

**Verification scenarios**: normal consensus · consensus after conflict · no consensus after 2 rounds · insufficient PDF evidence · MCP failure · LLM failure · recovery after restart · no duplicate Notion publishing · no duplicates from the reducer · no personal data in traces

**Results so far**: automated tests run on a fake LLM; Postgres tests use a separate test database. With the real LLM, C003 → conditional pass and C008 → hidden text detected, hold; the full Drive → LLM → salary MCP → Postgres → approval → Notion path was run for real.
Across the 8 counterfactual pairs (real LLM, 3 runs each), 4 pairs had identical distributions and 4 differed by one run. The same candidate varies that much between repeated runs, so this is not evidence of bias; more runs per pair are needed to decide. No attribute cue words appeared in the outputs. A resume + portfolio upload (C012) to the real Drive inbox was screened as a single candidate, and the same pair attached through **Start screening** reached awaiting approval within a minute. Trace masking is unit-tested only; sending to Langfuse is not verified.

## Roadmap

- [x] Planning, case research, and design decisions (`docs/PROJECT_CONTEXT.md`, Korean)
- [x] Role definition, fictional salary bands, 20 synthetic applicant profiles
- [x] Render the synthetic PDFs
- [x] Screening graph with fake implementations + passing verification scenarios
- [x] FastAPI + checkpoints + separate approval and publishing
- [x] Connect salary band MCP server → Drive → Notion
- [x] Jinja2 pages (applicant list, review card detail, approval)
- [x] Automatic Drive intake (PDF only: application fields extracted from the resume)
- [x] Counterfactual pair evaluation, LLM failure fallbacks
- [x] Recruiting admin pages (home, jobs, filters, Drive inbox tab, display-only pseudonyms)
- [x] Group portfolios and cover letters with the resume; label evidence locations by document type
- [x] End-to-end Drive → screening check with 10 fictional applicants using real-world file names
- [x] Drive links per applicant; attach documents on the page → upload to the inbox → automatic screening
- [ ] Langfuse (masked tracing, Prompt Registry, Dataset evaluation)
- [ ] Outer agent loop + rubric intake
- [ ] Deep Agent document verification (sub-agents: career timeline, achievement evidence)
- [x] Update the `docs/WALKTHROUGH.md` example with real run results
- [ ] Criteria learning loop (feedback → suggestion → approval → re-evaluation) _(planned)_
- [ ] More developer rubrics: frontend, data engineering _(planned)_

**Future direction (out of current scope)** — Keeping the `template_id` in state, rubrics and reviewer prompts as data, and external integrations behind Ports,
other hiring templates such as store / part-time hiring (application forms, hourly wage checks) or a solo founder hiring a collaborator (project rate checks) could be added as plugins.

<p align="right">(<a href="#readme-top">back to top</a>)</p>

## References

**Statistics** (Korean sources)

- Ministry of SMEs and Startups, *2024 SME Basic Statistics* (Aug 2026)
- Ministry of SMEs and Startups & Korea Institute of Startup and Entrepreneurship Development, *2023 Startup Survey* (Jan 2026)
- Saramin HR Lab, 2022 hiring review survey / Greeting, *2026 AI Hiring Strategy Report*

**Design references**

- LinkedIn Engineering, [How we engineered LinkedIn's Hiring Assistant](https://www.linkedin.com/blog/engineering/ai/how-we-engineered-linkedins-hiring-assistant)
- LangChain Interrupt 2026, [60% Faster Time-to-Interview: Transforming Hiring with AI Agents](https://www.youtube.com/watch?v=LUemJGG2k4c)
- [mjlee0914/voice-to-mail-agent](https://github.com/mjlee0914/voice-to-mail-agent) — layered structure · FastAPI + AsyncPostgresSaver + interrupt pattern

**Risk cases and regulation**

| Case | What went wrong | How this project responds |
|---|---|---|
| [Amazon scraps its AI recruiting tool (2018)](https://www.euronews.com/2018/10/10/amazon-scraps-secret-ai-recruiting-tool-that-showed-bias-against-women) | Trained on past resumes that were mostly from men, it rated women applicants lower | Excluded attributes, counterfactual resume pair checks |
| [Mobley v. Workday (ongoing)](https://www.fisherphillips.com/en/news-insights/ai-workplace-screener-faces-bias-lawsuit.html) · [June 2026 ruling](https://news.bloomberglaw.com/daily-labor-report/workday-loses-bid-to-toss-ai-discrimination-suit-in-california) | Alleged discrimination by AI screening; vendor liability at issue | No automatic rejection; "AI recommendation" until approved |
| [Eightfold AI class action (Jan 2026)](https://fortune.com/2026/01/26/job-seekers-suing-ai-hiring-tool-eightfold-allegedly-compiling-secretive-reports/) | Alleged evaluation with data applicants could neither see nor correct | Only submitted documents as evidence; every judgment carries its source location |
| [McHire / Paradox.ai data exposure (2025)](https://www.securityweek.com/mcdonalds-chatbot-recruitment-platform-leaked-64-million-job-applications/) | A default password, plus an API where changing an ID number showed another applicant's data | Server-generated UUID thread_id; ownership check on every request |
| [Hidden prompt injection in resumes (Duke et al., USENIX Security 2026)](https://pratt.duke.edu/news/thwarting-prompt-injection/) | Growing attempts to manipulate AI screening with white or tiny text | Hidden text detection, raw text passed only as data, read-only tools |

- Regulation: [Korea's AI Basic Act — hiring AI is high-impact AI (Korean)](https://www.lawtimes.co.kr/news/articleView.html?idxno=220865) · [EU AI Act — hiring AI is high-risk; obligations delayed to Dec 2027](https://ogletree.com/insights-resources/blog-posts/eu-nears-approval-of-agreement-to-delay-rules-for-ai-use-in-employment-decisions/) · [NYC Local Law 144 — annual independent bias audit](https://www.nyc.gov/site/dca/about/automated-employment-decision-tools.page)

---

<sub>All applicant, company, and salary data in this repository is fictional, for demonstration only.</sub>
