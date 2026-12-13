"""ApplicationExtractorPort 구현: 이력서 PDF → 지원서 항목 (지원서 JSON이 없을 때만 쓴다).

- PDF는 doc_verify와 같은 파서로 읽어 숨은 글씨를 뺀다 (인젝션 방어).
- LLM은 기간·처우 조건을 '옮겨 적기'만 하고, 총 경력 연수는 코드(policies.total_years)가 계산한다.
- 결과의 희망 연봉은 호출한 쪽이 runtime context로만 넘긴다 (상태·체크포인트·로그에 남기지 않음).
"""
from datetime import date

from src.screening.domain.policies import total_years
from src.screening.domain.service.ports import ExtractedApplication, ResumeSourcePort
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort
from src.screening.infrastructure.pdf_parser import parse_pdf

EMPTY = ExtractedApplication(declared_years_of_exp=None, desired_salary=None, available_in_weeks=None)


class LlmApplicationExtractor:
    def __init__(self, resume_source: ResumeSourcePort, llm: ScreeningLLMPort, today: date | None = None):
        self._source = resume_source
        self._llm = llm
        self._today = today

    async def extract(self, file_ref: str) -> ExtractedApplication:
        file = await self._source.fetch(file_ref)
        doc = parse_pdf(file.file_ref, file.content)
        if not doc.has_text_layer:  # 스캔본: 읽을 글씨가 없으면 추측하지 않는다
            return EMPTY
        out = await self._llm.extract_application([{"pages": doc.pages}])
        today = self._today or date.today()
        try:
            years = total_years(
                [(p.start, p.end) for p in out.employments],
                [(p.start, p.end) for p in out.leaves],
                today,
            )
        except ValueError:  # LLM이 날짜 형식을 지키지 않음 → 추측하지 않고 '확인 불가'
            years = None
        salary = out.desired_salary if out.desired_salary and 0 < out.desired_salary <= 100_000 else None
        weeks = out.available_in_weeks if out.available_in_weeks is not None and 0 <= out.available_in_weeks <= 52 else None
        return ExtractedApplication(declared_years_of_exp=years, desired_salary=salary, available_in_weeks=weeks)
