"""화면 표시용 한국어 가명: 같은 코드 → 같은 이름, 겹치지 않음, 먼저 접수한 사람의 이름은 그대로."""
from src.screening.presentation.pseudonyms import GIVEN_NAMES, NAMES, assign_names


def test_same_alias_same_name_and_unique():
    aliases = [f"C{i:03d}" for i in range(1, 80)]
    names = assign_names(aliases)
    assert len(set(names.values())) == len(aliases)  # 겹치지 않음
    assert assign_names(aliases) == names  # 매번 같음
    assert all(n[1:] in GIVEN_NAMES for n in names.values())


def test_later_arrivals_do_not_rename_earlier_ones():
    first = assign_names(["C001", "C005"])
    later = assign_names(["C001", "C005", "D-1d91f2a5", "CF5A"])
    assert later["C001"] == first["C001"] and later["C005"] == first["C005"]


def test_falls_back_to_code_when_names_run_out():
    aliases = [f"X{i}" for i in range(len(NAMES) + 1)]
    names = assign_names(aliases)
    assert names[aliases[-1]] == aliases[-1]
