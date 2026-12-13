"""thread 소유권 저장소 Port (D15). thread_id는 서버가 만든 UUID, 누가 만들었는지 기록한다."""
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class ThreadRecord:
    thread_id: str
    owner_id: str
    candidate_alias: str
    created_at: datetime


class ThreadOwnerRepository(Protocol):
    async def create(self, thread_id: str, owner_id: str, candidate_alias: str) -> None: ...

    async def get(self, thread_id: str) -> ThreadRecord | None: ...

    async def list_by_owner(self, owner_id: str) -> list[ThreadRecord]: ...
