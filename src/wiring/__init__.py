"""앱 시작·종료 때 인프라를 만들고 닫는다. infrastructure를 import하는 유일한 층."""
from contextlib import asynccontextmanager

from langgraph.checkpoint.memory import InMemorySaver

from src.screening.application.service import ScreeningService
from src.screening.infrastructure.langgraph.screening_graph import build_screening_graph
from src.screening.infrastructure.repositories.thread_owner import (
    InMemoryThreadOwnerRepository,
    PostgresThreadOwnerRepository,
)
from src.shared.core.config import Settings
from src.shared.infra.observability import build_langfuse_callbacks
from src.wiring.screening import build_llm, build_screening_ports, load_role_spec


@asynccontextmanager
async def screening_runtime(settings: Settings, *, ports=None, llm=None):
    """(ScreeningService)를 만들어 빌려주고, 끝나면 DB 연결을 닫는다.

    DATABASE_URL이 있으면 AsyncPostgresSaver + Postgres thread_owner (재시작해도 유지),
    없으면 메모리 (테스트·빠른 데모용). 테스트는 ports/llm을 직접 넣을 수 있다.
    """
    role_spec = load_role_spec(settings)
    ports = ports or build_screening_ports(settings)
    llm = llm or build_llm(settings, role_spec)
    run_config = {"callbacks": build_langfuse_callbacks(settings)}

    def make_service(checkpointer, owners) -> ScreeningService:
        graph = build_screening_graph(
            resume_source=ports.resume_source,
            salary_band=ports.salary_band,
            card_publisher=ports.card_publisher,
            llm=llm,
            role_spec=role_spec,
            checkpointer=checkpointer,
        )
        return ScreeningService(graph=graph, owners=owners, run_config=run_config)

    if settings.database_url is None:
        yield make_service(InMemorySaver(), InMemoryThreadOwnerRepository())
        return

    from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver
    from psycopg.rows import dict_row
    from psycopg_pool import AsyncConnectionPool

    pool = AsyncConnectionPool(
        settings.database_url.get_secret_value(),
        min_size=1,
        max_size=10,
        open=False,
        # AsyncPostgresSaver가 요구하는 연결 옵션
        kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row},
    )
    await pool.open()
    try:
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()  # 체크포인트 테이블 생성 (이미 있으면 그대로)
        owners = PostgresThreadOwnerRepository(pool)
        await owners.setup()
        yield make_service(checkpointer, owners)
    finally:
        await pool.close()
