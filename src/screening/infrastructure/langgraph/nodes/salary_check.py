"""처우 확인 노드: 연봉 밴드 MCP를 노드에서 직접 호출 (LLM 도구 호출 아님, D13).

희망 연봉은 runtime.context에서만 꺼내 쓰고, 상태에는 밴드 레벨과 위치만 남긴다.
"""
from langgraph.runtime import Runtime

from src.screening.domain.enums import ConflictSource, IssueCode, SalaryPosition
from src.screening.domain.service.ports import SalaryBandPort
from src.screening.domain.state import CandidateScreeningState, ScreeningContext
from src.screening.infrastructure.langgraph.nodes.common import add_error, conflict
from src.shared.core.exceptions import SalaryBandError

NODE = "salary_check"


def make_salary_check(salary_band: SalaryBandPort):
    async def salary_check(state: CandidateScreeningState, runtime: Runtime[ScreeningContext]) -> dict:
        desired = runtime.context.desired_salary if runtime.context else None

        # D14 보완: 희망 연봉을 안 적었으면 MCP를 부르지 않고, 쟁점도 만들지 않는다
        if desired is None:
            return {"salary_check": {"band_level": None, "position": SalaryPosition.NOT_PROVIDED.value}}

        if state.get("years_of_exp") is None:  # 경력 연수를 몰라 밴드를 고를 수 없음 → MCP 호출 안 함
            return {
                "salary_check": {"band_level": None, "position": SalaryPosition.UNKNOWN.value},
                "conflict_reasons": [
                    conflict(0, ConflictSource.SYSTEM, IssueCode.SALARY_UNKNOWN, "경력 연수 확인 불가로 처우 확인 불가")
                ],
            }

        try:
            result = await salary_band.compare(state["years_of_exp"], desired)
        except SalaryBandError as e:  # MCP 실패 → 폴백: 처우 확인 불가 쟁점으로 남기고 계속
            return {
                "salary_check": {"band_level": None, "position": SalaryPosition.UNKNOWN.value},
                "conflict_reasons": [
                    conflict(0, ConflictSource.SYSTEM, IssueCode.SALARY_UNKNOWN, "연봉 밴드 조회 실패로 처우 확인 불가")
                ],
                "errors": add_error(state, NODE, e.code),
            }

        update: dict = {"salary_check": {"band_level": result.band_level, "position": str(result.position)}}
        if result.position == SalaryPosition.ABOVE:
            update["conflict_reasons"] = [
                conflict(0, ConflictSource.SYSTEM, IssueCode.SALARY_ABOVE_BAND,
                         f"희망 연봉이 {result.band_level} 밴드 상단 초과")  # 금액은 쓰지 않는다
            ]
        return update

    return salary_check
