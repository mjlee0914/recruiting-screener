"""JSON API (/v1). thread_id는 UUID 형식만 받는다 (형식이 틀리면 422)."""
from uuid import UUID

from fastapi import APIRouter, status

from src.screening.application.service import ScreenCommand
from src.screening.presentation.dependencies import CurrentUser, Service
from src.screening.presentation.schemas import (
    ApprovalRequest,
    DossierResponse,
    ErrorResponse,
    ScreenRequest,
    ScreenResponse,
)

router = APIRouter(prefix="/v1/candidate", tags=["candidate"])
ERRORS = {401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 409: {"model": ErrorResponse}}


@router.post("/screen", status_code=status.HTTP_202_ACCEPTED, response_model=ScreenResponse, responses=ERRORS)
async def screen(
    body: ScreenRequest,
    user: CurrentUser,
    service: Service,
) -> ScreenResponse:
    """심사를 백그라운드로 시작하고 서버가 만든 thread_id를 바로 돌려준다. 진행 상황은 dossier로 조회."""
    thread_id = await service.screen(
        user,
        ScreenCommand(
            candidate_alias=body.candidate_alias,
            target_role=body.target_role,
            resume_files=body.resume_files,
            declared_years_of_exp=body.application.declared_years_of_exp,
            desired_salary=body.application.desired_salary,
            available_in_weeks=body.application.available_in_weeks,
        ),
    )
    return ScreenResponse(thread_id=thread_id)


@router.get("/{thread_id}/dossier", response_model=DossierResponse, responses=ERRORS)
async def get_dossier(
    thread_id: UUID,
    user: CurrentUser,
    service: Service,
) -> dict:
    return await service.get_dossier(user, str(thread_id))


@router.post("/{thread_id}/approval", response_model=DossierResponse, responses=ERRORS)
async def approve(
    thread_id: UUID,
    body: ApprovalRequest,
    user: CurrentUser,
    service: Service,
) -> dict:
    """사람의 결정으로 승인 대기(interrupt)를 재개한다. 승인일 때만 Notion 발행 노드로 간다."""
    return await service.approve(user, str(thread_id), body.model_dump(mode="json", exclude_none=True))
