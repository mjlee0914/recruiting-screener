"""트레이스 PII 마스킹 (§9 '트레이스 PII': 이름·원문·희망연봉 없음)."""
import json

from src.shared.infra.observability import REDACTED, mask_pii


def test_data_block_in_llm_input_is_redacted():
    prompt = '<data>\n{"pages": ["홍길동 010-1234-5678 결제 API 개발"]}\n</data>'
    masked = mask_pii(data=prompt)
    assert "홍길동" not in masked and "결제" not in masked


def test_resume_keys_are_redacted_but_codes_kept():
    state = {
        "candidate_alias": "C003",
        "final_decision": "CONDITIONAL",
        "resume_facts": {"facts": [{"claim": "결제 실패율 2.1% → 0.6%", "evidence_quote": "..."}]},
        "conflict_reasons": [{"issue_code": "R2", "summary": "FastAPI 운영 근거 부족", "attempt": 0}],
        "desired_salary": 6800,
    }
    masked = mask_pii(data=state)
    text = json.dumps(masked, ensure_ascii=False)
    assert masked["candidate_alias"] == "C003"
    assert masked["final_decision"] == "CONDITIONAL"
    assert masked["conflict_reasons"][0]["issue_code"] == "R2"
    assert masked["desired_salary"] == REDACTED
    for leaked in ["2.1%", "FastAPI 운영", "6800"]:
        assert leaked not in text


def test_structured_output_json_string_is_masked():
    output = json.dumps({"verdict": "PASS", "summary": "결제 게이트웨이 경험", "issues": []}, ensure_ascii=False)
    masked = json.loads(mask_pii(data=output))
    assert masked["verdict"] == "PASS"
    assert masked["summary"] == REDACTED


def test_email_and_phone_anywhere():
    masked = mask_pii(data="연락처 dev@example.com / 010-9876-5432")
    assert "example.com" not in masked and "9876" not in masked
