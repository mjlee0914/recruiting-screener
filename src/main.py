"""FastAPI 앱. 실행: uv run uvicorn src.main:app --reload

lifespan에서 체크포인터·DB 풀을 열고 닫는다. 예외는 코드·짧은 메시지로만 응답한다
(내부 예외 원문·이력서 내용을 응답에 넣지 않음).
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from src.screening.presentation.routers.v1.router import router as v1_router
from src.screening.presentation.routers.web import router as web_router
from src.shared.core.config import Settings, get_settings
from src.shared.core.exceptions import AppError
from src.wiring import screening_runtime

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, **runtime_overrides) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        async with screening_runtime(settings, **runtime_overrides) as service:
            app.state.screening_service = service
            yield

    app = FastAPI(title="AI 서류 검토·면접 가이드", lifespan=lifespan)

    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(status_code=exc.status_code, content={"code": exc.code, "message": exc.message})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        # 입력값(희망 연봉 등)을 그대로 되돌려주지 않도록 위치와 종류만
        fields = [{"loc": list(e["loc"]), "type": e["type"]} for e in exc.errors()]
        return JSONResponse(status_code=422, content={"code": "VALIDATION_ERROR", "fields": fields})

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        logger.error("unhandled error: %s", type(exc).__name__)
        return JSONResponse(status_code=500, content={"code": "INTERNAL_ERROR", "message": "서버 오류입니다."})

    app.include_router(v1_router)
    app.include_router(web_router)
    return app


app = create_app()
