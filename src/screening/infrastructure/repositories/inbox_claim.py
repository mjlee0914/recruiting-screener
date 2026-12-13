"""접수함 처리 기록 저장소: Postgres(운영) + 메모리(테스트·DB 없을 때)."""
import asyncio

from psycopg_pool import AsyncConnectionPool

SETUP_SQL = [
    """CREATE TABLE IF NOT EXISTS drive_inbox_claim (
        file_id    text PRIMARY KEY,
        owner_id   text NOT NULL,
        thread_id  uuid,
        claimed_at timestamptz NOT NULL DEFAULT now()
    )""",
]


class PostgresInboxClaimRepository:
    def __init__(self, pool: AsyncConnectionPool):
        self._pool = pool

    async def setup(self) -> None:
        async with self._pool.connection() as conn:
            for sql in SETUP_SQL:
                await conn.execute(sql)

    async def is_claimed(self, file_id: str) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute("SELECT 1 FROM drive_inbox_claim WHERE file_id = %s", (file_id,))
            return await cur.fetchone() is not None

    async def claim(self, file_id: str, owner_id: str) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "INSERT INTO drive_inbox_claim (file_id, owner_id) VALUES (%s, %s) "
                "ON CONFLICT (file_id) DO NOTHING RETURNING file_id",
                (file_id, owner_id),
            )
            return await cur.fetchone() is not None

    async def attach_thread(self, file_id: str, thread_id: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "UPDATE drive_inbox_claim SET thread_id = %s WHERE file_id = %s", (thread_id, file_id)
            )

    async def thread_for(self, file_id: str) -> str | None:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "SELECT thread_id::text AS thread_id FROM drive_inbox_claim WHERE file_id = %s", (file_id,)
            )
            row = await cur.fetchone()
            if row is None:
                return None
            return row["thread_id"] if isinstance(row, dict) else row[0]  # 앱 풀은 dict_row

    async def release(self, file_id: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute("DELETE FROM drive_inbox_claim WHERE file_id = %s AND thread_id IS NULL", (file_id,))


class InMemoryInboxClaimRepository:
    def __init__(self):
        self._rows: dict[str, dict] = {}
        self._lock = asyncio.Lock()

    async def setup(self) -> None:
        return None

    async def is_claimed(self, file_id: str) -> bool:
        return file_id in self._rows

    async def claim(self, file_id: str, owner_id: str) -> bool:
        async with self._lock:
            if file_id in self._rows:
                return False
            self._rows[file_id] = {"owner_id": owner_id, "thread_id": None}
            return True

    async def attach_thread(self, file_id: str, thread_id: str) -> None:
        self._rows[file_id]["thread_id"] = thread_id

    async def thread_for(self, file_id: str) -> str | None:
        row = self._rows.get(file_id)
        return row["thread_id"] if row else None

    async def release(self, file_id: str) -> None:
        async with self._lock:
            row = self._rows.get(file_id)
            if row and row["thread_id"] is None:
                del self._rows[file_id]
