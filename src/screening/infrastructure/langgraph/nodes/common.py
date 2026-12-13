"""노드들이 같이 쓰는 작은 도우미."""
from src.screening.domain.enums import ConflictSource
from src.screening.domain.policies import open_issues  # noqa: F401 (노드들이 여기서 import)
from src.screening.domain.state import CandidateScreeningState, ConflictReason


def conflict(
    attempt: int,
    source: ConflictSource,
    issue_code: str,
    summary: str,
    evidence_quote: str | None = None,
    location: str | None = None,
    resolved: bool = False,
) -> ConflictReason:
    return {
        "attempt": attempt,
        "source": source,
        "issue_code": issue_code,
        "summary": summary,
        "evidence_quote": evidence_quote,
        "location": location,
        "resolved": resolved,
    }


def add_error(state: CandidateScreeningState, node: str, code: str) -> list[dict]:
    """errors에는 노드 이름과 예외 code만 남긴다 (예외 메시지 원문 금지)."""
    return [*state.get("errors", []), {"node": node, "code": code}]
