"""LLM 호출 실패 폴백 (그래프가 멈추지 않고, PASS로 흘러가지 않고, 기록이 남는다).

+ 상태(체크포인트)에 enum 객체가 아닌 순수 문자열만 들어가는지 확인
"""
import asyncio
from enum import Enum

from src.screening.infrastructure.langgraph.fake_llm import ScriptedLLM, review
from tests.graph.test_screening_scenarios import codes, run, start_state


class FlakyLLM(ScriptedLLM):
    """지정한 메서드가 앞에서부터 fail_times번 실패하는 가짜 LLM."""

    def __init__(self, *, fail: dict[str, int], **kw):
        super().__init__(**kw)
        self.fail = fail

    def _maybe_fail(self, name: str):
        if self.fail.get(name, 0) > 0:
            self.fail[name] -= 1
            raise TimeoutError("llm timeout (secret prompt text must not leak)")

    async def extract_facts(self, documents):
        self._maybe_fail("extract_facts")
        return await super().extract_facts(documents)

    async def review(self, role, payload):
        self._maybe_fail(f"review_{role}")
        return await super().review(role, payload)

    async def critique(self, role, own, other):
        self._maybe_fail(f"critique_{role}")
        return await super().critique(role, own, other)

    async def supervisor_feedback(self, open_issues):
        self._maybe_fail("supervisor_feedback")
        return await super().supervisor_feedback(open_issues)

    async def interview_questions(self, open_issues):
        self._maybe_fail("interview_questions")
        return await super().interview_questions(open_issues)


def screen(fail: dict[str, int], tech=None, hr=None):
    llm = FlakyLLM(fail=fail, tech=tech or [review("PASS")], hr=hr or [review("PASS")])
    state, visited, _ = asyncio.run(run(llm, start_state("C001", 4.9), 5400))
    return state, visited


def error_nodes(state) -> set[str]:
    return {e["node"] for e in state["errors"] if e["code"] == "LLM_ERROR"}


def test_fact_extraction_failure_holds_without_guessing():
    state, visited = screen({"extract_facts": 1})
    assert state["final_decision"] == "HOLD"
    assert state["resume_facts"]["facts"] == []
    assert "REVIEW_INCOMPLETE" in codes(state)
    assert "doc_verify" in error_nodes(state) and visited[-1] == "build_card"


def test_both_reviewers_fail_in_parallel_without_crash():
    state, _ = screen({"review_tech": 99, "review_hr": 99})
    assert state["final_decision"] == "HOLD"  # PASS로 흘러가지 않는다
    assert {"tech_review", "hr_review"} <= error_nodes(state)  # 병렬 실패 기록이 둘 다 남음


def test_one_reviewer_fails_then_recovers_in_next_round():
    state, visited = screen({"review_tech": 1})
    assert visited.count("tech_review") == 2  # 미합의 → supervisor 재검토 라운드에서 다시 호출
    assert state["final_decision"] == "PASS" and state["is_consensus"]
    assert "tech_review" in error_nodes(state)  # 실패했던 기록은 남는다


def test_one_reviewer_keeps_failing_ends_unresolved():
    state, _ = screen({"review_tech": 99})
    assert state["final_decision"] in ("UNRESOLVED", "HOLD")
    assert state["reconciliation_attempts"] == 2  # 2회 제한은 그대로


def test_critique_failure_keeps_independent_reviews():
    state, _ = screen({"critique_tech": 1, "critique_hr": 1})
    assert state["peer_critique"]["tech"]["verdict"] == "PASS"
    assert "peer_critique" in error_nodes(state)


def test_supervisor_failure_uses_default_feedback():
    state, _ = screen({"supervisor_feedback": 99}, tech=[review("HOLD", "R3")], hr=[review("PASS")])
    assert state["review_feedback"].startswith("다음 쟁점의 근거를")
    assert "supervisor" in error_nodes(state)


def test_question_failure_uses_issue_based_questions():
    state, _ = screen({"interview_questions": 1}, tech=[review("CONDITIONAL", "R3")], hr=[review("CONDITIONAL")])
    qs = state["interview_questions"]
    assert len(qs) == 3 and {q["targets_issue"] for q in qs} == {"R3"}


def test_error_records_have_no_exception_message():
    state, _ = screen({"review_tech": 99, "extract_facts": 0})
    assert "secret prompt" not in str(state["errors"])
    assert all(e.get("error_type") == "TimeoutError" for e in state["errors"] if e["code"] == "LLM_ERROR")


def _walk(x):
    if isinstance(x, dict):
        for k, v in x.items():
            yield k
            yield from _walk(v)
    elif isinstance(x, (list, tuple)):
        for v in x:
            yield from _walk(v)
    else:
        yield x


def test_state_holds_plain_strings_not_enums():
    state, _ = screen({}, tech=[review("CONDITIONAL", "R3")], hr=[review("PASS")])
    enums = [v for v in _walk(state) if isinstance(v, Enum)]
    assert enums == [], f"enum in state: {enums[:3]}"
