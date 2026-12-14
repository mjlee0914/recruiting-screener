"""계층 의존성 규칙 검사 (PROJECT_CONTEXT §4: presentation → application → domain ← infrastructure).

src/ 아래 모든 import(함수 안의 늦은 import 포함)를 AST로 읽어 금지된 방향이 없는지 본다.
규칙을 어기는 import가 생기면 어느 파일 몇 번째 줄인지와 함께 실패한다.
"""
import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[2] / "src"
FRAMEWORKS = ("langgraph", "langchain", "langchain_core", "langchain_openai", "langfuse", "fastapi", "starlette",
              "psycopg", "mcp", "jinja2")


def imports_of(folder: Path) -> list[tuple[str, int, str]]:
    found = []
    for path in folder.rglob("*.py") if folder.is_dir() else [folder]:
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                found += [(str(path.relative_to(SRC.parent)), node.lineno, a.name) for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                found.append((str(path.relative_to(SRC.parent)), node.lineno, node.module))
    return found


def violations(folder: str, forbidden: tuple[str, ...]) -> list[str]:
    return [
        f"{file}:{line} imports {module}"
        for file, line, module in imports_of(SRC / folder)
        if any(module == f or module.startswith(f + ".") for f in forbidden)
    ]


RULES = [
    # (검사할 곳, 금지 대상, 이유)
    ("screening/domain",
     ("src.screening.application", "src.screening.infrastructure", "src.screening.presentation", "src.wiring",
      "src.shared.infra", "src.salary_mcp_server", "pydantic", "yaml", *FRAMEWORKS),
     "domain은 순수 규칙·상태·Port만. 다른 계층도 프레임워크도 모른다"),
    ("screening/application",
     ("src.screening.infrastructure", "src.screening.presentation", "src.wiring", "src.salary_mcp_server",
      *FRAMEWORKS),
     "application은 Port만 안다. 심사가 LangGraph로 도는지 모른다"),
    ("screening/presentation",
     ("src.screening.infrastructure", "src.wiring", "src.salary_mcp_server"),
     "presentation은 application을 통해서만 일한다"),
    ("screening/infrastructure",
     ("src.screening.application", "src.screening.presentation", "src.wiring"),
     "infrastructure는 domain의 Port를 구현할 뿐, 유스케이스·화면을 모른다"),
    ("salary_mcp_server",
     ("src.screening", "src.wiring"),
     "연봉 밴드 서비스는 별도 서비스다. screening 안쪽 구현에 기대지 않는다"),
    ("shared", ("src.screening", "src.wiring", "src.salary_mcp_server"), "shared는 특정 도메인을 모른다"),
    ("main.py", ("src.screening.infrastructure",), "구현체 조립은 wiring만 한다"),
]


@pytest.mark.parametrize(("folder", "forbidden", "why"), RULES, ids=[r[0] for r in RULES])
def test_layer_dependencies(folder, forbidden, why):
    assert violations(folder, forbidden) == [], why


def test_checker_catches_a_violation():
    """검사기 자체가 동작하는지: 실제로 있는 import를 금지 목록에 넣으면 잡아야 한다."""
    assert violations("screening/application", ("src.screening.domain",))
