"""Google OAuth: refresh token → access token (1시간짜리) 자동 갱신.

refresh token은 처음 한 번 scripts/google_oauth_login.py로 받아 .secrets/google_token.json에 저장한다
(git 제외, 권한 600). 토큰 값은 로그·오류 메시지에 절대 쓰지 않는다.
"""
import asyncio
import json
import time
from pathlib import Path

import httpx

TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE_READONLY = "https://www.googleapis.com/auth/drive.readonly"
DRIVE_FILE = "https://www.googleapis.com/auth/drive.file"  # 이 앱이 만든 파일에만 쓰기 (화면 업로드)


class GoogleAuthError(Exception):
    pass


class GoogleTokenProvider:
    def __init__(self, client_id: str, client_secret: str, token_path: Path):
        self._client_id = client_id
        self._client_secret = client_secret
        self._token_path = token_path
        self._access_token: str | None = None
        self._expires_at = 0.0
        self._lock = asyncio.Lock()

    def _refresh_token(self) -> str:
        if not self._token_path.is_file():
            raise GoogleAuthError("google token file missing: run scripts/google_oauth_login.py")
        token = json.loads(self._token_path.read_text()).get("refresh_token")
        if not token:
            raise GoogleAuthError("refresh_token missing in token file")
        return token

    async def access_token(self) -> str:
        async with self._lock:  # 동시에 여러 노드가 불러도 갱신은 한 번만
            if self._access_token and time.time() < self._expires_at - 60:
                return self._access_token
            async with httpx.AsyncClient(timeout=10) as client:
                r = await client.post(
                    TOKEN_URL,
                    data={
                        "client_id": self._client_id,
                        "client_secret": self._client_secret,
                        "refresh_token": self._refresh_token(),
                        "grant_type": "refresh_token",
                    },
                )
            if r.status_code != 200:
                # 응답 본문에 토큰이 섞일 수 있어 상태 코드와 error 코드만 남긴다
                code = r.json().get("error", "unknown") if r.headers.get("content-type", "").startswith("application/json") else "unknown"
                raise GoogleAuthError(f"token refresh failed: {r.status_code} {code}")
            data = r.json()
            self._access_token = data["access_token"]
            self._expires_at = time.time() + int(data.get("expires_in", 3600))
            return self._access_token
