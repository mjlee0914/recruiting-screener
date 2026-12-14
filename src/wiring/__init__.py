"""앱 시작·종료 때 인프라를 만들고 닫는다. infrastructure를 import하는 유일한 층."""
import asyncio
import contextlib
from contextlib import asynccontextmanager

from langgraph.checkpoint.memory import InMemorySaver

from src.screening.application.inbox_poller import DriveInboxPoller
from src.screening.application.service import ScreeningService
from src.screening.infrastructure.application_extractor import LlmApplicationExtractor
from src.screening.infrastructure.langgraph.engine import LangGraphWorkflow
from src.screening.infrastructure.langgraph.screening_graph import build_screening_graph
from src.screening.infrastructure.repositories.inbox_claim import (
    InMemoryInboxClaimRepository,
    PostgresInboxClaimRepository,
)
from src.screening.infrastructure.repositories.thread_owner import (
    InMemoryThreadOwnerRepository,
    PostgresThreadOwnerRepository,
)
from src.shared.core.config import Settings
from src.shared.infra.observability import build_langfuse_callbacks
from src.wiring.screening import (
    build_llm,
    build_resume_inbox,
    build_screening_ports,
    load_role_spec,
)


@asynccontextmanager
async def screening_runtime(settings: Settings, *, ports=None, llm=None, inbox=None):
    """(ScreeningService)를 만들어 빌려주고, 끝나면 DB 연결을 닫는다.

    접수함(inbox)이 있으면 Drive polling 작업을 함께 띄우고, 끝날 때 멈춘다.

    DATABASE_URL이 있으면 AsyncPostgresSaver + Postgres thread_owner (재시작해도 유지),
    없으면 메모리 (테스트·빠른 데모용). 테스트는 ports/llm을 직접 넣을 수 있다.
    """
    role_spec = load_role_spec(settings)
    ports = ports or build_screening_ports(settings)
    llm = llm or build_llm(settings, role_spec)
    inbox = inbox or build_resume_inbox(settings)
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
        return ScreeningService(
            workflow=LangGraphWorkflow(graph, run_config),
            owners=owners,
            resume_source=ports.resume_source,
        )

    @asynccontextmanager
    async def with_poller(service: ScreeningService, claims):
        if inbox is None:
            yield service
            return
        poller = DriveInboxPoller(
            inbox=inbox,
            claims=claims,
            service=service,
            owner_id=settings.drive_inbox_owner,
            extractor=LlmApplicationExtractor(ports.resume_source, llm),
            interval_s=settings.drive_poll_interval_s,
            settle_s=settings.drive_inbox_settle_s,
        )
        service.inbox_poller = poller
        task = asyncio.create_task(poller.run_forever())
        try:
            yield service
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
            await poller.aclose()  # 업로드 직후 확인 작업도 멈춘다

    if settings.database_url is None:
        service = make_service(InMemorySaver(), InMemoryThreadOwnerRepository())
        async with with_poller(service, InMemoryInboxClaimRepository()) as s:
            yield s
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
        claims = PostgresInboxClaimRepository(pool)
        await claims.setup()
        async with with_poller(make_service(checkpointer, owners), claims) as service:
            yield service
    finally:
        await pool.close()
