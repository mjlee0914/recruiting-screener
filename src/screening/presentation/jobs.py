"""채용 공고 목록과 지원자 목록 필터 (화면 전용).

심사 기준(루브릭)이 있는 공고는 backend-engineer 하나뿐이다 (D23).
나머지 공고는 '여러 직무가 함께 있는 채용 관리 화면'을 보여 주기 위한 자리이며,
심사 기준이 없으므로 심사를 시작할 수 없다고 화면에 표시한다.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Job:
    job_id: str
    title: str
    department: str
    location: str
    work_type: str
    experience: str
    ready: bool  # 심사 기준(루브릭)이 있어 심사를 시작할 수 있는가


JOBS: tuple[Job, ...] = (
    Job("backend-engineer", "백엔드 개발자", "개발", "서울", "하이브리드", "경력 2~6년", True),
    Job("frontend-engineer", "프론트엔드 개발자", "개발", "서울", "하이브리드", "경력 2~5년", False),
    Job("data-engineer", "데이터 엔지니어", "개발", "서울", "하이브리드", "경력 3~7년", False),
)
JOBS_BY_ID = {j.job_id: j for j in JOBS}

# 단계 탭: (값, 표시 이름, 해당 상태들)
STAGES: tuple[tuple[str, str, frozenset[str]], ...] = (
    ("all", "전체", frozenset()),
    ("running", "심사 중", frozenset({"running"})),
    ("awaiting_approval", "승인 대기", frozenset({"awaiting_approval"})),
    ("published", "발행됨", frozenset({"published"})),
    ("rejected", "반려됨", frozenset({"rejected"})),
    ("attention", "오류", frozenset({"failed", "approved"})),  # 심사 실패 · 승인 후 발행 실패
)
STAGE_STATUSES = {value: statuses for value, _, statuses in STAGES}

FLAGS = {
    "issues": "미해결 쟁점 있음",
    "missing": "근거 부족",
    "injection": "숨은 글씨(인젝션) 의심",
}


def _has_flag(d: dict, flag: str) -> bool:
    if flag == "issues":
        return bool(d.get("open_issues"))
    if flag == "missing":
        return bool(d.get("missing"))
    if flag == "injection":
        return bool(d.get("injection_flag_count"))
    return True


def stage_counts(dossiers: list[dict]) -> dict[str, int]:
    counts = {"all": len(dossiers)}
    for value, _, statuses in STAGES[1:]:
        counts[value] = sum(d["status"] in statuses for d in dossiers)
    return counts


def filter_dossiers(
    dossiers: list[dict],
    *,
    stage: str = "all",
    decision: str = "",
    flag: str = "",
    q: str = "",
) -> list[dict]:
    """모르는 값은 '전체'로 취급한다 (화면 필터라 400을 내지 않음)."""
    statuses = STAGE_STATUSES.get(stage) or frozenset()
    q = q.strip().lower()
    out = []
    for d in dossiers:
        if statuses and d["status"] not in statuses:
            continue
        if decision and d.get("ai_recommendation") != decision:
            continue
        if flag in FLAGS and not _has_flag(d, flag):
            continue
        if q and not any(q in (d.get(k) or "").lower() for k in ("candidate_alias", "display_name")):
            continue
        out.append(d)
    return out
