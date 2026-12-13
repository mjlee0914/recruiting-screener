"""실제 LLM으로 합성 지원자 한 명을 심사해 보는 스모크 스크립트 (승인 직전까지).

실행: uv run python scripts/demo/run_real_llm.py C003
출력에는 가명·결정·쟁점 코드만 찍는다 (이력서 원문·희망 연봉 출력 금지).
"""
import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

import yaml
from langgraph.checkpoint.memory import InMemorySaver

from src.screening.domain.state import ScreeningContext
from src.screening.infrastructure.langgraph.screening_graph import build_screening_graph
from src.screening.infrastructure.llm.openai_llm import OpenAIScreeningLLM
from src.screening.infrastructure.mcp.fakes import (
    FakeCardPublisher,
    FakeResumeSource,
    FakeSalaryBand,
    load_bands,
)
from src.shared.core.config import get_settings


async def main(alias: str) -> None:
    s = get_settings()
    spec = yaml.safe_load(s.role_spec_path.read_text(encoding="utf-8"))
    app = json.loads((s.data_dir / "applications" / f"{alias}.json").read_text(encoding="utf-8"))
    llm = OpenAIScreeningLLM(s.llm_model, s.openai_api_key.get_secret_value(), spec)
    graph = build_screening_graph(
        resume_source=FakeResumeSource(s.data_dir),
        salary_band=FakeSalaryBand(load_bands(s.role_spec_path)),
        card_publisher=FakeCardPublisher(),
        llm=llm,
        role_spec=spec,
        checkpointer=InMemorySaver(),
    )
    state = await graph.ainvoke(
        {
            "candidate_ref": alias,
            "resume_files": app["resume_files"],
            "candidate_alias": alias,
            "target_role": app["target_role"],
            "years_of_exp": app["declared_years_of_exp"],
            "available_in_weeks": app["available_in_weeks"],
        },
        {"configurable": {"thread_id": str(uuid.uuid4())}},
        context=ScreeningContext(desired_salary=app["desired_salary"]),
    )
    print(f"alias={alias} decision={state['final_decision']} consensus={state['is_consensus']} "
          f"attempts={state['reconciliation_attempts']}")
    print("facts:", len(state["resume_facts"]["facts"]), "missing:", state["resume_facts"]["missing"],
          "injection_flags:", len(state["resume_facts"]["injection_flags"]))
    print("tech:", state["peer_critique"]["tech"]["verdict"], "| hr:", state["peer_critique"]["hr"]["verdict"])
    for c in state["conflict_reasons"]:
        print(f"  ({c['attempt']}, {c['source']}, {c['issue_code']}) resolved={c['resolved']}")
    for q in state["interview_questions"]:
        print("  Q:", q["targets_issue"], "-", q["question"][:60])


if __name__ == "__main__":
    asyncio.run(main(sys.argv[1] if len(sys.argv) > 1 else "C003"))
