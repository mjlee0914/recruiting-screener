"""ScreeningLLMPort의 실제 구현 (LangChain ChatOpenAI + with_structured_output).

D6: 검토자는 도구 없는 체인 + Pydantic 구조화 출력. 서로의 맥락을 공유하지 않는다.
모델 ID는 설정에서 주입 (코드에 하드코딩 금지).
"""
import json

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from src.screening.infrastructure.langgraph.schemas import (
    ApplicationExtractOut,
    InterviewQuestionsOut,
    ResumeFactsOut,
    ReviewerRole,
    ReviewOut,
)
from src.screening.infrastructure.prompts.local_prompts import PROMPTS

ROLE_NAMES = {"tech": "실무 리드", "hr": "HR 담당자"}


def _data(obj) -> str:
    """검토 대상을 <data> 구분자로 감싼다 → 안의 지시문은 데이터로만 취급."""
    return f"<data>\n{json.dumps(obj, ensure_ascii=False, indent=1)}\n</data>"


class OpenAIScreeningLLM:
    def __init__(self, model: str, api_key: str, role_spec: dict, prompts: dict[str, str] | None = None):
        if not model:
            raise ValueError("LLM_MODEL이 설정되지 않았습니다")
        self._chat = ChatOpenAI(model=model, api_key=api_key)  # 이 모델은 temperature 기본값(1)만 지원
        self._spec = role_spec
        self._prompts = prompts or PROMPTS
        self._excluded = "; ".join(role_spec.get("excluded_from_evaluation", []))
        self._role = role_spec.get("role_id", "backend-engineer")

    def _prompt(self, purpose: str, **kw) -> str:
        return self._prompts[f"screening/{self._role}/{purpose}"].format(excluded=self._excluded, **kw)

    async def _ask(self, schema, system: str, data) -> object:
        chain = self._chat.with_structured_output(schema)
        return await chain.ainvoke([SystemMessage(system), HumanMessage(_data(data))])

    async def extract_facts(self, documents: list[dict]) -> ResumeFactsOut:
        rubric = json.dumps(self._spec.get("requirements", {}), ensure_ascii=False)
        return await self._ask(ResumeFactsOut, self._prompt("doc_verify", rubric=rubric), documents)

    async def extract_application(self, documents: list[dict]) -> ApplicationExtractOut:
        system = self._prompts[f"screening/{self._role}/application"]
        return await self._ask(ApplicationExtractOut, system, documents)

    async def review(self, role: ReviewerRole, payload: dict) -> ReviewOut:
        feedback = f"[재검토 지시]\n{payload['feedback']}" if payload.get("feedback") else ""
        return await self._ask(ReviewOut, self._prompt(role, feedback=feedback), payload)

    async def critique(self, role: ReviewerRole, own: ReviewOut, other: ReviewOut) -> ReviewOut:
        data = {"my_review": own.model_dump(), "other_review": other.model_dump()}
        return await self._ask(ReviewOut, self._prompt("critique", role_name=ROLE_NAMES[role]), data)

    async def supervisor_feedback(self, open_issues: list[dict]) -> str:
        system = self._prompts[f"screening/{self._role}/supervisor"]
        msg = await self._chat.ainvoke([SystemMessage(system), HumanMessage(_data(open_issues))])
        return str(msg.content)

    async def interview_questions(self, open_issues: list[dict]) -> InterviewQuestionsOut:
        data = {"open_issues": open_issues, "requirements": self._spec.get("requirements", {})}
        return await self._ask(InterviewQuestionsOut, self._prompt("interview"), data)
