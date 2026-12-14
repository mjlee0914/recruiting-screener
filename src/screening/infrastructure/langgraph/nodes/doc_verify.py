"""서류 검증 노드: Drive에서 PDF 읽기 → 파싱(숨은 글씨 분리) → LLM으로 사실 추출.

PDF 원문은 이 함수의 지역 변수로만 존재하고, 반환(=상태)에는 resume_facts만 들어간다 (D7).
LLM이 뽑은 사실은 인용이 실제로 보이는 글씨에 있을 때만 남긴다 (숨은 글씨·지어낸 문장 인용 차단).
10단계에서 extract_facts 자리에 Deep Agent(Drive 읽기 전용 도구)가 들어온다.
"""
from src.screening.domain.enums import ConflictSource, IssueCode
from src.screening.domain.evidence import quote_found, sources_for
from src.screening.domain.service.ports import ResumeSourcePort
from src.screening.domain.state import CandidateScreeningState
from src.screening.infrastructure.langgraph.nodes.common import (
    add_error,
    conflict,
    llm_error,
)
from src.screening.infrastructure.langgraph.schemas import ScreeningLLMPort
from src.screening.infrastructure.pdf_parser import parse_pdf
from src.shared.core.exceptions import ResumeSourceError

NODE = "doc_verify"


def make_doc_verify(resume_source: ResumeSourcePort, llm: ScreeningLLMPort):
    async def doc_verify(state: CandidateScreeningState) -> dict:
        # 1) 파일 읽기. 실패하면 추측하지 않고 "문서 없음"으로 기록
        try:
            files = [await resume_source.fetch(ref) for ref in state["resume_files"]]
        except ResumeSourceError as e:
            return {
                "resume_facts": {"facts": [], "missing": ["document_unavailable"], "injection_flags": []},
                "conflict_reasons": [
                    conflict(0, ConflictSource.SYSTEM, IssueCode.EVIDENCE_MISSING, "이력서 파일을 읽지 못함")
                ],
                "errors": add_error(state, NODE, e.code),
            }

        # 2) 파싱: 보이는 글씨와 숨은 글씨 분리
        docs = [parse_pdf(f.file_ref, f.content) for f in files]
        injection_flags = [
            {"file": d.file_ref, "page": p, "kind": "hidden_text"} for d in docs for p in d.hidden_pages
        ]
        new_conflicts = []
        if injection_flags:
            new_conflicts.append(
                conflict(0, ConflictSource.SYSTEM, IssueCode.INJECTION_SUSPECTED,
                         f"숨은 글씨 {len(injection_flags)}곳 발견 (검토 입력에서 제외함)")
            )

        # 3) 텍스트가 하나도 없으면(스캔본) LLM을 부르지 않는다 → 내용 추측 금지
        readable = [d for d in docs if d.has_text_layer]
        if not readable:
            new_conflicts.append(
                conflict(0, ConflictSource.SYSTEM, IssueCode.EVIDENCE_MISSING,
                         "텍스트 레이어가 없는 문서(스캔본)라 사실을 추출하지 못함")
            )
            return {
                "resume_facts": {"facts": [], "missing": ["text_layer"], "injection_flags": injection_flags},
                "conflict_reasons": new_conflicts,
            }

        # 4) 사실 추출. 숨은 글씨는 이미 빠져 있다
        try:
            extracted = await llm.extract_facts(
                [{"file_ref": d.file_ref, "pages": d.pages} for d in readable]
            )
        except Exception as e:  # noqa: BLE001 — LLM 실패: 추측하지 않고 '사실 없음' → build_card 가드가 HOLD
            new_conflicts.append(
                conflict(0, ConflictSource.SYSTEM, IssueCode.REVIEW_INCOMPLETE,
                         "AI 사실 추출 실패 — 이력서를 사람이 직접 확인해야 함")
            )
            return {
                "resume_facts": {"facts": [], "missing": ["llm_unavailable"], "injection_flags": injection_flags},
                "conflict_reasons": new_conflicts,
                "errors": llm_error(state, NODE, e),
            }
        # 5) 인용 검사: 보이는 글씨에서 찾지 못한 인용의 사실은 뺀다 (개수만 기록, 내용은 남기지 않음)
        texts = {d.file_ref: "\n".join(d.pages) for d in readable}
        facts = [f for f in extracted.facts if quote_found(f.evidence_quote, sources_for(f.location, texts))]
        dropped = len(extracted.facts) - len(facts)
        if dropped:
            new_conflicts.append(
                conflict(0, ConflictSource.SYSTEM, IssueCode.QUOTE_UNVERIFIED,
                         f"AI가 단 인용 {dropped}건이 문서에서 확인되지 않아 해당 사실을 제외함")
            )
        if extracted.missing:
            new_conflicts.append(
                conflict(0, ConflictSource.SYSTEM, IssueCode.EVIDENCE_MISSING,
                         f"문서에서 확인할 수 없는 항목: {', '.join(extracted.missing)}")
            )
        return {
            "resume_facts": {
                "facts": [f.model_dump() for f in facts],
                "missing": extracted.missing,
                "injection_flags": injection_flags,
            },
            "conflict_reasons": new_conflicts,
        }

    return doc_verify
