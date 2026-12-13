"""학습용 데모: 서류철(CandidateScreeningState)이 노드 사이를 오가며 채워지는 모습.

실행: uv run python scripts/demo/state_flow.py

- 진짜 LLM·MCP 없이, 정해진 값을 돌려주는 가짜 노드만 쓴다.
- 시나리오는 C005와 비슷하다: 기술은 좋지만 연봉 초과 + 합류 12주 → 2회 조정 후 미합의.
- 지켜볼 것: 1회차 조정에서 실무 리드가 0라운드 R3 쟁점을 "해결됨"으로 다시 보낸다.
  merge_conflicts_dedup 덕분에 쟁점이 2장이 되지 않고, 원래 자리에서 내용만 바뀐다.
- 실제 그래프에 있는 supervisor·peer_critique 노드는 흐름을 단순하게 보이려고 생략했다.
"""

import sys
from pathlib import Path

# scripts/ 아래에서 실행해도 `from src...` import가 되도록 프로젝트 루트를 경로에 추가
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from langgraph.graph import END, START, StateGraph

from src.screening.domain.enums import (
    ConflictSource,
    FinalDecision,
    IssueCode,
)
from src.screening.domain.state import (
    CandidateScreeningState,
    ConflictReason,
)

MAX_ATTEMPTS = 2  # 과제 요구사항: 조정 2회 후에도 미합의면 종료


def reason(attempt, source, code, summary, resolved=False) -> ConflictReason:
    return {
        "attempt": attempt,
        "source": source,
        "issue_code": code,
        "summary": summary,
        "evidence_quote": None,
        "location": None,
        "resolved": resolved,
    }


# ── 가짜 노드들: 서류철을 받아서 "자기 칸만" 채워 돌려준다 ──────────────
def doc_verify(state: CandidateScreeningState) -> dict:
    return {
        "resume_facts": {
            "facts": [{"claim": "피크 초당 3,000건 처리", "location": "p.1 경력 1"}],
            "missing": [],
            "injection_flags": [],
        }
    }


def salary_check(state: CandidateScreeningState) -> dict:
    # 희망 연봉 금액은 서류철에 넣지 않는다. 비교 결과(위치)만 남긴다.
    return {"salary_check": {"band_level": "L3", "position": "above"}}


def tech_review(state: CandidateScreeningState) -> dict:
    attempt = state.get("reconciliation_attempts", 0)
    if attempt == 0:
        new = [reason(0, ConflictSource.TECH, "R3", "DB 개선 근거가 한 줄뿐")]
    else:
        # 재검토: 0라운드에 낸 R3 쟁점을 '해결됨'으로 다시 보낸다 (같은 키!)
        new = [reason(0, ConflictSource.TECH, "R3", "CPU 85%→40% 근거 확인", True)]
    return {"tech_review": {"verdict": "PASS"}, "conflict_reasons": new}


def hr_review(state: CandidateScreeningState) -> dict:
    attempt = state.get("reconciliation_attempts", 0)
    if attempt == 0:
        new = [reason(0, ConflictSource.HR, IssueCode.SALARY_ABOVE_BAND, "밴드 상단 초과")]
    else:
        new = [reason(attempt, ConflictSource.HR, "H3", "합류 12주, 기준 4주")]
    return {"hr_review": {"verdict": "HOLD"}, "conflict_reasons": new}


def reconcile(state: CandidateScreeningState) -> dict:
    agreed = state["tech_review"]["verdict"] == state["hr_review"]["verdict"]
    return {
        "is_consensus": agreed,
        "reconciliation_attempts": state.get("reconciliation_attempts", 0) + 1,
    }


def build_card(state: CandidateScreeningState) -> dict:
    decision = (
        FinalDecision.CONDITIONAL if state["is_consensus"] else FinalDecision.UNRESOLVED
    )
    return {"final_decision": decision}


# ── 결재 순서(엣지): 다음에 누구 책상으로 갈지 코드로 정한다 (D5) ──────────
def after_reconcile(state: CandidateScreeningState):
    if state["is_consensus"] or state["reconciliation_attempts"] >= MAX_ATTEMPTS:
        return "build_card"
    return ["tech_review", "hr_review"]  # 미합의 → 두 검토자에게 다시 보냄


def build_graph():
    g = StateGraph(CandidateScreeningState)
    for name, fn in [
        ("doc_verify", doc_verify),
        ("salary_check", salary_check),
        ("tech_review", tech_review),
        ("hr_review", hr_review),
        ("reconcile", reconcile),
        ("build_card", build_card),
    ]:
        g.add_node(name, fn)
    g.add_edge(START, "doc_verify")
    g.add_edge("doc_verify", "salary_check")
    g.add_edge("salary_check", "tech_review")  # 두 검토는 동시에(병렬) 실행된다
    g.add_edge("salary_check", "hr_review")
    g.add_edge(["tech_review", "hr_review"], "reconcile")  # 둘 다 끝나야 reconcile
    g.add_conditional_edges(
        "reconcile", after_reconcile, ["tech_review", "hr_review", "build_card"]
    )
    g.add_edge("build_card", END)
    return g.compile()


def show_conflicts(conflicts: list[ConflictReason]) -> None:
    for c in conflicts:
        mark = "해결" if c["resolved"] else "미해결"
        key = f"({c['attempt']}, {c['source']}, {c['issue_code']})"
        print(f"      {key:<38} {mark:<4} {c['summary']}")


def main() -> None:
    graph = build_graph()
    start: CandidateScreeningState = {
        "candidate_ref": "drive-file-C005",
        "candidate_alias": "C005",
        "target_role": "backend-engineer",
        "years_of_exp": 5.2,
        "conflict_reasons": [],
        "reconciliation_attempts": 0,
    }
    print("서류철이 노드를 지나가는 순서 (각 단계에서 노드가 채운 칸)\n")
    step = 0
    for mode, chunk in graph.stream(start, stream_mode=["updates", "values"]):
        if mode == "updates":
            for node, written in chunk.items():
                step += 1
                print(f"[{step:>2}] {node:<13} → 채운 칸: {', '.join(written)}")
        else:  # values: 이번 단계가 끝난 뒤 서류철 전체
            if chunk.get("conflict_reasons"):
                print("      └ 지금 쌓인 쟁점 (키 = attempt, source, issue_code):")
                show_conflicts(chunk["conflict_reasons"])
            print()
            final = chunk
    print("최종 결과")
    print(f"  조정 횟수: {final['reconciliation_attempts']}")
    print(f"  합의 여부: {final['is_consensus']}")
    print(f"  AI 권고:   {final['final_decision']}")
    print(f"  쟁점 수:   {len(final['conflict_reasons'])}개 (노드는 쟁점을 4번 보냈다)")


if __name__ == "__main__":
    main()
