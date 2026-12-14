"""미해결 쟁점 정책: 핵심 쟁점(필수·HR·시스템)과 우대 사항 미확인을 따로 센다."""
from src.screening.domain.policies import open_issues, open_preferred


def reason(attempt, source, code, *, resolved=False, preferred=None) -> dict:
    r = {"attempt": attempt, "source": source, "issue_code": code, "summary": code,
         "evidence_quote": None, "location": None, "resolved": resolved}
    if preferred is not None:  # None = 이 칸이 생기기 전 스레드
        r["preferred"] = preferred
    return r


def test_preferred_items_are_counted_separately():
    state = {"conflict_reasons": [
        reason(0, "tech", "R3", preferred=False),
        reason(0, "hr", "H1", preferred=False),
        reason(0, "system", "SALARY_ABOVE_BAND", preferred=False),
        *[reason(0, "tech", f"P{n}", preferred=True) for n in range(1, 6)],
    ]}

    assert [c["issue_code"] for c in open_issues(state)] == ["R3", "H1", "SALARY_ABOVE_BAND"]
    assert [c["issue_code"] for c in open_preferred(state)] == ["P1", "P2", "P3", "P4", "P5"]


def test_resolved_preferred_item_is_not_listed():
    state = {"conflict_reasons": [
        reason(0, "tech", "P1", preferred=True),
        reason(1, "tech", "P1", preferred=True, resolved=True),  # 재검토에서 해결
    ]}
    assert open_preferred(state) == []


def test_legacy_conflicts_without_flag_stay_core_issues():
    """우대 표시가 생기기 전 스레드는 지금까지처럼 모두 핵심 쟁점으로 센다 (조용히 줄지 않게)."""
    state = {"conflict_reasons": [reason(0, "tech", "P1"), reason(0, "tech", "R2")]}
    assert len(open_issues(state)) == 2
    assert open_preferred(state) == []
