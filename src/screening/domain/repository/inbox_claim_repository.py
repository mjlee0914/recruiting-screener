"""접수함 파일 처리 기록 Port. 같은 Drive 파일을 두 번 심사하지 않게 한다.

claim()은 '처음 차지한 쪽만 True'인 원자적 연산이어야 한다 (Postgres: INSERT ... ON CONFLICT DO NOTHING).
앱 재시작·poller 2개 동시 실행에도 한 파일은 한 번만 심사된다.
"""
from typing import Protocol


class InboxClaimRepository(Protocol):
    async def is_claimed(self, file_id: str) -> bool: ...

    async def claim(self, file_id: str, owner_id: str) -> bool:
        """처음이면 기록하고 True, 이미 있으면 False."""
        ...

    async def attach_thread(self, file_id: str, thread_id: str) -> None: ...
