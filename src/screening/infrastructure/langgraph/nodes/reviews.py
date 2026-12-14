"""교차 검토 노드: tech_review ∥ hr_review (독립) → peer_critique (서로의 쟁점 검토).

독립성(D6): 각 검토자 payload에는 상대 검토 결과를 넣지 않는다. 서로 다른 상태 키에 기록한다.
payload에는 가명·추출된 사실·코드만 넣는다 (이름·원문·희망 연봉 없음).
검토자는 추출된 사실만 보므로, 쟁점의 근거 인용은 그 사실들의 인용 안에 있어야 한다.
아니면(데이터 경로·지어낸 문장·지원서 값) 쟁점은 두고 인용·위치만 지운다.
"""
from src.screening.domain.enums import ConflictSource, IssueCode
from src.screening.domain.evidence import quote_from_facts
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import conflict, llm_error
from src.screening.infrastructure.langgraph.schemas import (
    ReviewerRole,
    ReviewOut,
    ScreeningLLMPort,
)


def _payload(role: ReviewerRole, state: CandidateScreeningState, role_spec: dict) -> dict:
    facts = state["resume_facts"]
    common = {
        "round": state.get("reconciliation_attempts", 0),
        "feedback": state.get("review_feedback"),
        "target_role": state["target_role"],
        "facts": facts["facts"],
        "missing": facts["missing"],
        "injection_flag_count": len(facts["injection_flags"]),
        "excluded_from_evaluation": role_spec.get("excluded_from_evaluation", []),
    }
    if role == "tech":
        return {**common, "requirements": role_spec.get("requirements", {})}
    return {
        **common,
        "hr_checks": role_spec.get("hr_checks", []),
        "years_of_exp": state["years_of_exp"],
        "application_source": state.get("application_source", "form"),
        "available_in_weeks": state.get("available_in_weeks"),
        "salary_check": state["salary_check"],
    }


def _to_conflicts(attempt: int, source: ConflictSource, result: ReviewOut, preferred: set[str]) -> list:
    return [
        conflict(attempt, source, i.issue_code, i.summary, i.evidence_quote, i.location, i.resolved,
                 preferred=i.issue_code in preferred)
        for i in result.issues
    ]


def preferred_codes(role_spec: dict) -> set[str]:
    """루브릭의 우대 사항 ID. 'P로 시작하면 우대' 같은 규칙을 코드에 두지 않고 루브릭 데이터를 따른다."""
    return {p["id"] for p in role_spec.get("requirements", {}).get("preferred", [])}


def allowed_codes(role: ReviewerRole, role_spec: dict) -> set[str]:
    """역할별로 낼 수 있는 쟁점 코드. 실무 리드는 R·P, HR은 H만 (LLM이 범위를 넘으면 코드가 버린다)."""
    if role == "tech":
        req = role_spec.get("requirements", {})
        return {r["id"] for r in req.get("required", []) + req.get("preferred", [])}
    return {h["id"] for h in role_spec.get("hr_checks", [])}


def scoped_codes(allowed: set[str], state: CandidateScreeningState) -> set[str]:
    """상태에 따라 판단하지 않는 HR 항목을 뺀다 (LLM이 올려도 코드가 버림).

    - H2: 지원서 없이 이력서에서 경력을 계산했으면 자기 자신과 비교라 뺀다.
    - H3: 입사 가능 시점을 안 적었으면 희망 연봉 미제시(D14 보완)와 같이 쟁점이 아니라
          '처우 협의 단계에서 확인'으로 둔다.
    """
    excluded = set()
    if state.get("application_source") == "resume":
        excluded.add("H2")
    if state.get("available_in_weeks") is None:
        excluded.add("H3")
    return allowed - excluded


def _in_scope(result: ReviewOut, allowed: set[str]) -> ReviewOut:
    return result.model_copy(update={"issues": [i for i in result.issues if i.issue_code in allowed]})


def _cited(result: ReviewOut, state: CandidateScreeningState) -> ReviewOut:
    """추출된 사실의 인용에서 찾을 수 없는 근거 인용은 지운다 (쟁점 자체는 남긴다)."""
    fact_quotes = [f["evidence_quote"] for f in state["resume_facts"]["facts"]]
    issues = [
        i if i.evidence_quote is None or quote_from_facts(i.evidence_quote, fact_quotes)
        else i.model_copy(update={"evidence_quote": None, "location": None})
        for i in result.issues
    ]
    return result.model_copy(update={"issues": issues})


def failed_review(role: ReviewerRole) -> ReviewOut:
    """LLM 검토 실패 시 대신 넣는 결과. HOLD라서 PASS로 흘러가지 않고,
    상대가 다른 의견이면 미합의 → supervisor 재검토 라운드에서 다시 호출된다(자연스러운 재시도)."""
    name = "실무 리드" if role == "tech" else "HR"
    return ReviewOut(verdict="HOLD", summary=f"{name} AI 검토 실패 — 사람이 직접 확인해야 합니다", issues=[])


def _failure_conflict(attempt: int, role: ReviewerRole, stage: str) -> list:
    name = "실무 리드" if role == "tech" else "HR"
    return [conflict(attempt, ConflictSource.SYSTEM, IssueCode.REVIEW_INCOMPLETE, f"{name} AI {stage} 실패")]


def make_reviewer(role: ReviewerRole, llm: ScreeningLLMPort, role_spec: dict):
    source = ConflictSource.TECH if role == "tech" else ConflictSource.HR
    allowed = allowed_codes(role, role_spec)
    preferred = preferred_codes(role_spec)

    async def reviewer(state: CandidateScreeningState) -> dict:
        attempt = state.get("reconciliation_attempts", 0)
        try:
            raw = await llm.review(role, _payload(role, state, role_spec))
        except Exception as e:  # noqa: BLE001 — 그래프를 멈추지 않고 HOLD + 기록
            return {
                f"{role}_review": failed_review(role).model_dump(mode="json"),
                "conflict_reasons": _failure_conflict(attempt, role, "검토"),
                "errors": llm_error(state, f"{role}_review", e, attempt=attempt),
            }
        result = _cited(_in_scope(raw, scoped_codes(allowed, state)), state)
        return {
            f"{role}_review": result.model_dump(mode="json"),
            "conflict_reasons": _to_conflicts(attempt, source, result, preferred),
        }

    reviewer.__name__ = f"{role}_review"
    return reviewer


def make_peer_critique(llm: ScreeningLLMPort, role_spec: dict):
    tech_allowed, hr_allowed = allowed_codes("tech", role_spec), allowed_codes("hr", role_spec)
    preferred = preferred_codes(role_spec)

    async def peer_critique(state: CandidateScreeningState) -> dict:
        tech = ReviewOut.model_validate(state["tech_review"])
        hr = ReviewOut.model_validate(state["hr_review"])
        # 독립 결과(tech_review/hr_review)는 그대로 두고, 상대를 본 뒤의 결과는 따로 기록
        attempt = state.get("reconciliation_attempts", 0)
        errors, failed = [], []

        async def revise(role: ReviewerRole, own: ReviewOut, other: ReviewOut, allowed: set[str]) -> ReviewOut:
            try:
                return _cited(_in_scope(await llm.critique(role, own=own, other=other), allowed), state)
            except Exception as e:  # noqa: BLE001 — 상호 검토 실패: 독립 검토 결과를 그대로 유지
                errors.extend(llm_error(state, "peer_critique", e, role=role, attempt=attempt))
                failed.append(role)
                return own

        tech_after = await revise("tech", tech, hr, tech_allowed)
        hr_after = await revise("hr", hr, tech, scoped_codes(hr_allowed, state))
        update = {
            "peer_critique": {
                "tech": tech_after.model_dump(mode="json"),
                "hr": hr_after.model_dump(mode="json"),
            },
            # 같은 키(attempt, source, code)면 dedup reducer가 제자리에서 덮어씀 → 해결 표시 반영
            "conflict_reasons": _to_conflicts(attempt, ConflictSource.TECH, tech_after, preferred)
            + _to_conflicts(attempt, ConflictSource.HR, hr_after, preferred),
        }
        if errors:
            update["errors"] = errors
        return update

    return peer_critique
