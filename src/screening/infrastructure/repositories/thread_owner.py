"""thread_owner 저장소 구현: Postgres(운영) + 메모리(테스트·DB 없을 때)."""
from datetime import UTC, datetime

from psycopg_pool import AsyncConnectionPool

from src.screening.domain.repository.thread_owner_repository import ThreadRecord

# prepared statement는 한 번에 한 문장만 실행할 수 있어 나눠 둔다
SETUP_SQL = [
    """CREATE TABLE IF NOT EXISTS thread_owner (
        thread_id       uuid PRIMARY KEY,
        owner_id        text NOT NULL,
        candidate_alias text NOT NULL,
        created_at      timestamptz NOT NULL DEFAULT now()
    )""",
    "CREATE INDEX IF NOT EXISTS thread_owner_owner_idx ON thread_owner (owner_id, created_at DESC)",
]


class PostgresThreadOwnerRepository:
    def __init__(self, pool: AsyncConnectionPool):
        self._pool = pool

    async def setup(self) -> None:
        async with self._pool.connection() as conn:
            for sql in SETUP_SQL:
                await conn.execute(sql)

    async def create(self, thread_id: str, owner_id: str, candidate_alias: str) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                "INSERT INTO thread_owner (thread_id, owner_id, candidate_alias) VALUES (%s, %s, %s)",
                (thread_id, owner_id, candidate_alias),
            )

    async def get(self, thread_id: str) -> ThreadRecord | None:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "SELECT thread_id::text, owner_id, candidate_alias, created_at "
                "FROM thread_owner WHERE thread_id = %s",
                (thread_id,),
            )
            row = await cur.fetchone()
        return _record(row) if row else None

    async def list_by_owner(self, owner_id: str) -> list[ThreadRecord]:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "SELECT thread_id::text, owner_id, candidate_alias, created_at "
                "FROM thread_owner WHERE owner_id = %s ORDER BY created_at DESC",
                (owner_id,),
            )
            rows = await cur.fetchall()
        return [_record(r) for r in rows]


def _record(row) -> ThreadRecord:
    if isinstance(row, dict):
        return ThreadRecord(**row)
    return ThreadRecord(*row)


class InMemoryThreadOwnerRepository:
    def __init__(self):
        self._rows: dict[str, ThreadRecord] = {}

    async def setup(self) -> None:
        return None

    async def create(self, thread_id: str, owner_id: str, candidate_alias: str) -> None:
        self._rows[thread_id] = ThreadRecord(thread_id, owner_id, candidate_alias, datetime.now(UTC))

    async def get(self, thread_id: str) -> ThreadRecord | None:
        return self._rows.get(thread_id)

    async def list_by_owner(self, owner_id: str) -> list[ThreadRecord]:
        rows = [r for r in self._rows.values() if r.owner_id == owner_id]
        return sorted(rows, key=lambda r: r.created_at, reverse=True)
