"""Postgres 접수함 claim: 동시에 여러 번 claim해도 정확히 1번만 True (테스트 전용 DB 없으면 skip)."""
import asyncio
import uuid

import pytest
from psycopg.rows import dict_row
from psycopg_pool import AsyncConnectionPool

from src.screening.infrastructure.repositories.inbox_claim import (
    PostgresInboxClaimRepository,
)
from tests.integration.pg import pg_settings


def test_concurrent_claims_win_once():
    s = pg_settings()
    if s is None:
        pytest.skip("Postgres 없음")

    async def t():
        pool = AsyncConnectionPool(s.database_url.get_secret_value(), min_size=1, max_size=5, open=False,
                                   kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row})
        await pool.open()
        repo = PostgresInboxClaimRepository(pool)
        await repo.setup()
        file_id = f"test-{uuid.uuid4()}"
        try:
            results = await asyncio.gather(*(repo.claim(file_id, "alice") for _ in range(5)))
            assert results.count(True) == 1
            assert await repo.is_claimed(file_id)
            assert await repo.thread_for(file_id) is None  # 아직 심사 전
            thread_id = str(uuid.uuid4())
            await repo.attach_thread(file_id, thread_id)
            assert await repo.thread_for(file_id) == thread_id  # 앱과 같은 dict_row 풀에서
            assert await repo.thread_for("no-such-file") is None
        finally:
            async with pool.connection() as conn:
                await conn.execute("DELETE FROM drive_inbox_claim WHERE file_id = %s", (file_id,))
            await pool.close()

    asyncio.run(t())
