"""요청마다 필요한 것: 현재 사용자, 서비스.

⚠️ 데모 인증: X-User-Id 헤더(API) 또는 demo_user 쿠키(화면)로 사용자를 구분한다.
실제 운영에서는 로그인/JWT 등으로 바꿔야 한다. 소유권 확인 로직(service._ensure_owner)은 그대로 쓴다.
"""
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException, Request

from src.screening.application.service import ScreeningService

USER_PATTERN = r"^[a-z0-9_-]{2,32}$"


def get_current_user(
    x_user_id: str | None = Header(default=None, pattern=USER_PATTERN),
    demo_user: str | None = Cookie(default=None, pattern=USER_PATTERN),
) -> str:
    user = x_user_id or demo_user
    if not user:
        raise HTTPException(status_code=401, detail={"code": "UNAUTHENTICATED", "message": "로그인이 필요합니다."})
    return user


def get_service(request: Request) -> ScreeningService:
    return request.app.state.screening_service


# 라우터에서 `user: CurrentUser, service: Service`로 쓰는 FastAPI 권장 방식 (Annotated 의존성)
CurrentUser = Annotated[str, Depends(get_current_user)]
Service = Annotated[ScreeningService, Depends(get_service)]
