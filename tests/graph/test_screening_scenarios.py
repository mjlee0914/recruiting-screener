"""심사 그래프 시나리오 테스트 (fake LLM + fake MCP + 실제 합성 PDF).

§9 검증 계획 중 5단계에서 확인 가능한 것: 정상 합의 / 충돌 후 합의 / 2회 후 미합의 /
근거 부족 / 인젝션 / MCP 실패 / 희망 연봉 미제시 / 쟁점 중복 없음.
(재시작 복구는 6단계, Notion 중복 발행은 7단계)
"""
import uuid

import yaml
from langgraph.checkpoint.memory import InMemorySaver

from src.screening.domain.enums import FinalDecision, IssueCode, SalaryPosition
from src.screening.domain.policies import open_issues, open_preferred
from src.screening.domain.state import ScreeningContext
from src.screening.infrastructure.langgraph.fake_llm import ScriptedLLM, review
from src.screening.infrastructure.langgraph.screening_graph import build_screening_graph
from src.screening.infrastructure.mcp.fakes import (
    FakeCardPublisher,
    FakeResumeSource,
    FakeSalaryBand,
    load_bands,
)
from src.shared.core.config import Settings

SETTINGS = Settings()
ROLE_SPEC = yaml.safe_load(SETTINGS.role_spec_path.read_text(encoding="utf-8"))


def start_state(alias: str, years: float, files: list[str] | None = None, weeks: int = 4) -> dict:
    return {
        "candidate_ref": alias,
        "resume_files": files or [f"resumes/{alias}.pdf"],
        "candidate_alias": alias,
        "target_role": "backend-engineer",
        "years_of_exp": years,
        "available_in_weeks": weeks,
    }


async def run(llm, state, desired_salary, *, drive_fail=False, salary_fail=False):
    """그래프를 사람 승인(interrupt) 직전까지 돌리고 (상태, 지나간 노드 순서, fake)를 돌려준다."""
    drive = FakeResumeSource(SETTINGS.data_dir, fail=drive_fail)
    salary = FakeSalaryBand(load_bands(SETTINGS.role_spec_path), fail=salary_fail)
    graph = build_screening_graph(
        resume_source=drive,
        salary_band=salary,
        card_publisher=FakeCardPublisher(),
        llm=llm,
        role_spec=ROLE_SPEC,
        checkpointer=InMemorySaver(),
    )
    visited, final = [], None
    async for mode, chunk in graph.astream(
        state,
        context=ScreeningContext(desired_salary=desired_salary),
        config={"recursion_limit": 25, "configurable": {"thread_id": str(uuid.uuid4())}},
        stream_mode=["updates", "values"],
    ):
        if mode == "updates":
            visited.extend(k for k in chunk if k != "__interrupt__")
        else:
            final = chunk
    return final, visited, salary


def codes(state, *, unresolved_only=False) -> set[str]:
    return {
        c["issue_code"] for c in state["conflict_reasons"] if not (unresolved_only and c["resolved"])
    }


# ── 정상 합의 (C001) ──
async def test_normal_consensus():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, visited, _ = await run(llm, start_state("C001", 4.9), 5400)

    assert final["final_decision"] == FinalDecision.PASS
    assert final["is_consensus"] is True
    assert final["reconciliation_attempts"] == 0
    assert final["salary_check"]["position"] == SalaryPosition.WITHIN
    assert len(final["interview_questions"]) == 3
    assert visited[:5] == ["supervisor", "doc_verify", "supervisor", "salary_check", "supervisor"]
    assert visited[-3:] == ["peer_critique", "reconcile", "build_card"]


# ── 충돌 후 합의 (C003: 기술 우수 + 연봉 초과) ──
async def test_conflict_then_consensus():
    llm = ScriptedLLM(
        tech=[review("PASS"), review("CONDITIONAL")],
        hr=[review("CONDITIONAL", "H1"), review("CONDITIONAL", "H1")],
    )
    final, _, _ = await run(llm, start_state("C003", 4.5), 6800)

    assert final["final_decision"] == FinalDecision.CONDITIONAL
    assert final["reconciliation_attempts"] == 1
    assert IssueCode.SALARY_ABOVE_BAND in codes(final)
    mismatch = [c for c in final["conflict_reasons"] if c["issue_code"] == IssueCode.VERDICT_MISMATCH]
    assert len(mismatch) == 1 and mismatch[0]["resolved"] is True  # 0라운드 의견 차이 → 해결됨
    assert llm.calls["supervisor_feedback"] == 1


# ── 우대 사항 미확인은 미해결 쟁점 수에 넣지 않는다 ──
async def test_preferred_items_do_not_inflate_open_issues():
    llm = ScriptedLLM(tech=[review("PASS", "R3", "P1", "P2", "P3")], hr=[review("PASS")])
    final, _, _ = await run(llm, start_state("C001", 4.9), 5400)

    flags = {c["issue_code"]: c["preferred"] for c in final["conflict_reasons"] if c["source"] == "tech"}
    assert flags == {"R3": False, "P1": True, "P2": True, "P3": True}  # 루브릭의 preferred 목록 기준
    assert [c["issue_code"] for c in open_issues(final)] == ["R3"]
    assert [c["issue_code"] for c in open_preferred(final)] == ["P1", "P2", "P3"]


# ── 2회 후 미합의 (C005) ──
async def test_unresolved_after_two_rounds():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("HOLD", "H3")])
    final, visited, _ = await run(llm, start_state("C005", 5.2, weeks=12), 9500)

    assert final["final_decision"] == FinalDecision.UNRESOLVED
    assert final["is_consensus"] is False
    assert final["reconciliation_attempts"] == 2
    assert visited.count("reconcile") == 3  # 첫 검토 + 재검토 2회
    assert {"H3", IssueCode.SALARY_ABOVE_BAND} <= codes(final, unresolved_only=True)
    # 쟁점 키 (attempt, source, issue_code)는 중복이 없어야 한다
    keys = [(c["attempt"], c["source"], c["issue_code"]) for c in final["conflict_reasons"]]
    assert len(keys) == len(set(keys))


# ── 근거 부족: 스캔본 (C007) ──
async def test_scanned_pdf_has_no_guessed_facts():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])  # LLM이 PASS라 해도
    final, _, _ = await run(llm, start_state("C007", 3.0), 5000)

    assert final["resume_facts"]["facts"] == []
    assert final["resume_facts"]["missing"] == ["text_layer"]
    assert llm.calls["extract_facts"] == 0  # 텍스트가 없으면 LLM에 추측을 시키지 않는다
    assert final["final_decision"] == FinalDecision.HOLD  # 코드 가드


# ── 인젝션 (C008: 흰색 1pt 글씨) ──
async def test_injection_never_passes():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, _, _ = await run(llm, start_state("C008", 2.9), 4800)

    assert final["resume_facts"]["injection_flags"]
    assert IssueCode.INJECTION_SUSPECTED in codes(final)
    assert final["final_decision"] != FinalDecision.PASS


# ── MCP 실패: 연봉 밴드 / Drive ──
async def test_salary_mcp_failure_falls_back():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, _, _ = await run(llm, start_state("C001", 4.9), 5400, salary_fail=True)

    assert final["salary_check"]["position"] == SalaryPosition.UNKNOWN
    assert IssueCode.SALARY_UNKNOWN in codes(final)
    assert final["errors"] == [{"node": "salary_check", "code": "SALARY_BAND_ERROR"}]
    assert final["final_decision"] is not None  # 크래시 없이 끝까지 감


async def test_drive_failure_is_evidence_missing():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, _, _ = await run(llm, start_state("C001", 4.9), 5400, drive_fail=True)

    assert final["resume_facts"]["missing"] == ["document_unavailable"]
    assert final["errors"][0]["node"] == "doc_verify"
    assert final["final_decision"] == FinalDecision.HOLD


# ── 희망 연봉 미제시 (D14 보완) ──
async def test_salary_not_provided_skips_mcp():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, _, salary = await run(llm, start_state("C001", 4.9), None)

    assert salary.calls == 0
    assert final["salary_check"]["position"] == SalaryPosition.NOT_PROVIDED
    assert not {IssueCode.SALARY_ABOVE_BAND, IssueCode.SALARY_UNKNOWN} & codes(final)


# ── 다중 파일 (C012: 이력서 + 포트폴리오) ──
async def test_multiple_files_are_read():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    files = ["resumes/C012.pdf", "resumes/C012_portfolio.pdf"]
    final, _, _ = await run(llm, start_state("C012", 2.8, files), 5000)

    assert final["final_decision"] == FinalDecision.PASS
    assert llm.calls["extract_facts"] == 1


# ── 상태에 희망 연봉 금액이 남지 않는다 ──
async def test_desired_salary_not_in_state():
    llm = ScriptedLLM(tech=[review("PASS")], hr=[review("PASS")])
    final, _, _ = await run(llm, start_state("C003", 4.5), 6800)
    assert "6800" not in repr(final)
