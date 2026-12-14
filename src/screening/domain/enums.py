"""도메인 상태값 (문자열 오타 방지용 enum)"""
from enum import StrEnum


class FinalDecision(StrEnum):
    """사람이 승인하기 전까지는 AI의 권고"""
    PASS = "PASS"
    CONDITIONAL = "CONDITIONAL"
    HOLD = "HOLD"
    REJECT = "REJECT" # 자동 탈락은 아님
    UNRESOLVED = "UNRESOLVED" # 조정을 2번 해도 합의가 나오지 않았을 때


class ConflictSource(StrEnum):
    TECH = "tech"
    HR = "hr"
    RECONCILE = "reconcile"
    SYSTEM = "system"  # 코드 검사(doc_verify, salary_check)가 만든 쟁점. LLM 판단 아님


class SalaryPosition(StrEnum):
    """희망 연봉이 연차 밴드의 어디에 있는지 (salary_check 결과)"""
    BELOW = "below"
    WITHIN = "within"
    ABOVE = "above"
    UNKNOWN = "unknown"  # 연봉 밴드 MCP 실패 → 시스템 문제
    NOT_PROVIDED = "not_provided"  # 지원자가 희망 연봉을 안 적음 → 정상 (D14 보완)


class IssueCode(StrEnum):
    """직무와 상관없이 노드가 만드는 고정 쟁점 코드.

    루브릭 항목 쟁점(R1, P2 등)은 직무마다 달라서 여기 넣지 않고 str로 기록한다.
    """
    SALARY_ABOVE_BAND = "SALARY_ABOVE_BAND"  # 희망 연봉이 밴드 상단 초과 (salary_check)
    SALARY_UNKNOWN = "SALARY_UNKNOWN"  # 연봉 밴드 MCP 실패로 처우 확인 불가
    EVIDENCE_MISSING = "EVIDENCE_MISSING"  # 이력서에 근거가 부족함 (doc_verify)
    INJECTION_SUSPECTED = "INJECTION_SUSPECTED"  # 숨은 글씨 등 프롬프트 인젝션 의심
    EXPERIENCE_MISMATCH = "EXPERIENCE_MISMATCH"  # 지원서 연차와 이력서 경력 기간 불일치
    VERDICT_MISMATCH = "VERDICT_MISMATCH"  # 실무 리드와 HR의 권고가 다름 (reconcile)
    REVIEW_INCOMPLETE = "REVIEW_INCOMPLETE"  # LLM 호출 실패로 AI 검토 일부가 빠짐 → 사람이 직접 확인
    QUOTE_UNVERIFIED = "QUOTE_UNVERIFIED"  # AI가 단 인용이 문서 글씨에 없어 그 사실을 뺌 (doc_verify)
