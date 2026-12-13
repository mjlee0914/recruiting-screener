"""conflict_reasons 중복 제거 reducer(merge_conflicts_dedup) 테스트 (D12)."""

from src.screening.domain.enums import ConflictSource, IssueCode
from src.screening.domain.state import ConflictReason, merge_conflicts_dedup


def make_reason(
    attempt: int,
    source: ConflictSource,
    issue_code: str,
    summary: str = "테스트 쟁점",
) -> ConflictReason:
    """쟁점 하나를 만드는 도우미. 중복 판별 키 3개만 받고 나머지는 기본값."""
    return {
        "attempt": attempt,
        "source": source,
        "issue_code": issue_code,
        "summary": summary,
        "evidence_quote": None,
        "location": None,
        "resolved": False,
    }


# 확인 내용: 다른 키는 둘다 남고, 새 것이 뒤에 붙음. (마지막 항목 확인 추가)
def test_new_key_is_appended():
    # 준비: 키가 다른 쟁점 두 개
    original_list = [make_reason(0, ConflictSource.TECH, "R3")]
    new_list = [make_reason(0, ConflictSource.TECH, IssueCode.SALARY_ABOVE_BAND)]

    # 실행
    result = merge_conflicts_dedup(original_list, new_list)

    # 확인: 둘 다 남고, 새 쟁점이 뒤에 붙는다
    assert len(result) == 2
    assert result[0]["issue_code"] == "R3"
    assert result[-1]["issue_code"] == IssueCode.SALARY_ABOVE_BAND


# 같은 키는 개수 그대로, 내용은 새것, 위치는 원래 자리. 
# 원본 리스트도 건드리지 않는다.
def test_same_key_is_overwritten_in_place():
    # 준비: R3 쟁점이 앞에, H3 쟁점이 뒤에 있는 상태에서 R3가 새 내용으로 다시 들어옴
    original_list = [
        make_reason(0, ConflictSource.TECH, "R3", summary="처음 내용"),
        make_reason(0, ConflictSource.HR, "H3"),
    ]
    new_list = [make_reason(0, ConflictSource.TECH, "R3", summary="바뀐 내용")]

    # 실행
    result = merge_conflicts_dedup(original_list, new_list)

    # 확인: 개수는 그대로, 내용은 새것, 위치는 원래 자리(맨 앞)
    assert len(result) == 2
    assert result[0]["issue_code"] == "R3"
    assert result[0]["summary"] == "바뀐 내용"
    assert result[1]["issue_code"] == "H3"
    # 원본 리스트는 건드리지 않는다 (체크포인트에 저장된 과거 상태 보호)
    assert original_list[0]["summary"] == "처음 내용"


# 같은 R3라도 라운드가 다르면 둘 다 남는다. (쟁점 이력)
def test_different_attempt_is_a_different_issue():
    # 준비: 같은 R3 쟁점이지만 0라운드(독립 검토)와 1라운드(조정)에서 각각 기록됨
    original_list = [make_reason(0, ConflictSource.TECH, "R3")]
    new_list = [make_reason(1, ConflictSource.TECH, "R3")]

    # 실행
    result = merge_conflicts_dedup(original_list, new_list)

    # 확인: 라운드별 기록이 둘 다 남는다 (쟁점 이력)
    assert [r["attempt"] for r in result] == [0, 1]


# 같은 결과가 두 번 들어와도 결과가 같다. (멱등, 재실행 안전)
def test_merging_same_input_twice_gives_same_result():
    # 준비: 노드가 재실행돼서 같은 결과를 한 번 더 보내는 상황
    original_list = [make_reason(0, ConflictSource.TECH, "R3")]
    new_list = [
        make_reason(0, ConflictSource.HR, IssueCode.SALARY_ABOVE_BAND),
        make_reason(0, ConflictSource.TECH, "R3", summary="재실행 결과"),
    ]

    # 실행: 한 번 합친 결과에 같은 new_list를 또 합친다
    once = merge_conflicts_dedup(original_list, new_list)
    twice = merge_conflicts_dedup(once, new_list)

    # 확인: 멱등(idempotent). 여러 번 해도 결과가 같고 중복이 쌓이지 않는다
    assert twice == once
    assert len(twice) == 2
