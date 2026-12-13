"""Langfuse 트레이싱 + PII 마스킹 (§7-3).

Langfuse에 남겨도 되는 것: 가명, 노드명, 결정, 쟁점 코드, 프롬프트 이름.
남기면 안 되는 것: 이력서 원문·인용, 이름·연락처, 희망 연봉, 검토 문장(이력서 내용이 섞일 수 있음).

방법: Langfuse(mask=...)에 마스킹 함수를 걸어, 전송 직전 모든 입출력을 통과시킨다.
- LLM 입력은 항상 <data>...</data>로 감싸 보내므로 그 블록을 통째로 가린다
- 이력서 내용이 들어갈 수 있는 키는 값을 가린다
- 이메일·전화번호 패턴은 어디에 있든 가린다
"""
import json
import re

REDACTED = "[REDACTED]"
REDACT_KEYS = {
    "evidence_quote", "claim", "quote", "summary", "question", "comment",
    "pages", "content", "text", "feedback", "review_feedback", "desired_salary",
    "facts", "location",
}
DATA_BLOCK = re.compile(r"<data>.*?</data>", re.DOTALL)
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
PHONE = re.compile(r"\b01[016789][-\s.]?\d{3,4}[-\s.]?\d{4}\b")


def _mask_str(s: str) -> str:
    s = DATA_BLOCK.sub(f"<data>{REDACTED}</data>", s)
    stripped = s.strip()
    if stripped.startswith(("{", "[")):  # 구조화 출력이 JSON 문자열로 올 때
        try:
            return json.dumps(mask_pii(json.loads(stripped)), ensure_ascii=False)
        except ValueError:
            pass
    return PHONE.sub(REDACTED, EMAIL.sub(REDACTED, s))


def mask_pii(data=None, **_kwargs):
    """Langfuse MaskFunction 규약: mask(data=...) → JSON 직렬화 가능한 값."""
    if isinstance(data, dict):
        return {k: (REDACTED if k in REDACT_KEYS and v not in (None, [], "") else mask_pii(v))
                for k, v in data.items()}
    if isinstance(data, (list, tuple)):
        return [mask_pii(v) for v in data]
    if isinstance(data, str):
        return _mask_str(data)
    return data


def build_langfuse_callbacks(settings) -> list:
    """키가 있으면 마스킹이 걸린 Langfuse 콜백을, 없으면 빈 목록을 돌려준다."""
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return []
    from langfuse import Langfuse
    from langfuse.langchain import CallbackHandler

    Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key.get_secret_value(),
        host=settings.langfuse_host,
        mask=mask_pii,
    )
    return [CallbackHandler(public_key=settings.langfuse_public_key)]
