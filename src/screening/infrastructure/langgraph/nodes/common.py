"""노드들이 같이 쓰는 작은 도우미."""
import logging

from src.screening.domain.enums import ConflictSource
from src.screening.domain.policies import open_issues, open_preferred  # noqa: F401 (노드들이 여기서 import)
from src.screening.domain.state import CandidateScreeningState, ConflictReason

logger = logging.getLogger(__name__)


def conflict(
    attempt: int,
    source: ConflictSource,
    issue_code: str,
    summary: str,
    evidence_quote: str | None = None,
    location: str | None = None,
    resolved: bool = False,
    preferred: bool = False,
) -> ConflictReason:
    # 상태(=체크포인트)에는 enum 객체가 아니라 순수 문자열만 넣는다 (msgpack 미등록 타입 경고 방지)
    return {
        "attempt": attempt,
        "source": str(source),
        "issue_code": str(issue_code),
        "summary": summary,
        "evidence_quote": evidence_quote,
        "location": location,
        "resolved": resolved,
        "preferred": preferred,
    }


LLM_ERROR = "LLM_ERROR"


def add_error(state: CandidateScreeningState, node: str, code: str, **extra) -> list[dict]:
    """errors에는 노드 이름과 예외 code만 남긴다 (예외 메시지 원문 금지).

    errors는 reducer(merge_errors_dedup)로 누적되므로 새 기록만 돌려준다.
    """
    return [{"node": node, "code": code, **extra}]


def llm_error(state: CandidateScreeningState, node: str, e: Exception, **extra) -> list[dict]:
    """LLM 호출 실패 기록. 예외 메시지는 프롬프트·응답 일부를 담을 수 있어 타입 이름만 남긴다."""
    logger.warning("llm call failed node=%s error=%s", node, type(e).__name__)
    return add_error(state, node, LLM_ERROR, error_type=type(e).__name__, **extra)
