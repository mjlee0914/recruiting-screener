"""시나리오대로 답하는 가짜 LLM. 그래프 흐름(라우팅·reducer·가드)을 LLM 없이 검증하는 용도.

tech/hr에 라운드별 검토 결과를 넣어 두면 reconciliation_attempts 번째 것을 돌려준다.
라운드보다 목록이 짧으면 마지막 것을 반복한다 (예: [PASS] → 매 라운드 PASS).
"""
from collections import Counter
from dataclasses import dataclass, field

from src.screening.infrastructure.langgraph.schemas import (
    ApplicationExtractOut,
    Fact,
    InterviewQuestion,
    InterviewQuestionsOut,
    Period,
    ResumeFactsOut,
    ReviewerRole,
    ReviewIssue,
    ReviewOut,
    Verdict,
)


def review(verdict: Verdict, *issue_codes: str) -> ReviewOut:
    """테스트에서 쓰기 쉬운 단축 함수: review("HOLD", "R3")"""
    return ReviewOut(
        verdict=verdict,
        summary=f"fake {verdict}",
        issues=[ReviewIssue(issue_code=c, summary=f"fake issue {c}") for c in issue_codes],
    )


def facts_from(documents: list[dict]) -> ResumeFactsOut:
    """기본 사실: 첫 문서에서 가장 긴 줄(보통 요약 문장)을 그대로 인용한다.

    doc_verify의 인용 검사를 통과하는 실제 문서 글씨여야 하고, 첫 줄(이름)은 인용하지 않는다.
    """
    first = documents[0]
    line = max((ln for p in first["pages"] for ln in p.splitlines()), key=len, default="")
    return ResumeFactsOut(
        facts=[Fact(claim="Python 백엔드 경력", evidence_quote=line.strip(), location=f"{first['file_ref']} p.1")]
    )


@dataclass
class ScriptedLLM:
    tech: list[ReviewOut]
    hr: list[ReviewOut]
    facts: ResumeFactsOut | None = None  # None이면 입력 문서에서 만든 기본 사실 (facts_from)
    calls: Counter = field(default_factory=Counter)  # 메서드별 호출 횟수
    application: ApplicationExtractOut = field(
        default_factory=lambda: ApplicationExtractOut(employments=[Period(start="2022.01")])
    )

    async def extract_facts(self, documents: list[dict]) -> ResumeFactsOut:
        self.calls["extract_facts"] += 1
        return self.facts if self.facts is not None else facts_from(documents)

    async def extract_application(self, documents: list[dict]) -> ApplicationExtractOut:
        self.calls["extract_application"] += 1
        return self.application

    async def review(self, role: ReviewerRole, payload: dict) -> ReviewOut:
        self.calls[f"review_{role}"] += 1
        rounds = self.tech if role == "tech" else self.hr
        return rounds[min(payload["round"], len(rounds) - 1)]

    async def critique(self, role: ReviewerRole, own: ReviewOut, other: ReviewOut) -> ReviewOut:
        self.calls[f"critique_{role}"] += 1
        return own  # fake는 상대 의견을 보고도 입장을 바꾸지 않는다

    async def supervisor_feedback(self, open_issues: list[dict]) -> str:
        self.calls["supervisor_feedback"] += 1
        codes = ", ".join(i["issue_code"] for i in open_issues)
        return f"다음 쟁점의 근거를 다시 확인하세요: {codes}"

    async def interview_questions(self, open_issues: list[dict]) -> InterviewQuestionsOut:
        self.calls["interview_questions"] += 1
        targets = [i["issue_code"] for i in open_issues] or ["R1"]
        return InterviewQuestionsOut(
            questions=[
                InterviewQuestion(question=f"fake question {n}", targets_issue=targets[n % len(targets)])
                for n in range(3)
            ]
        )
