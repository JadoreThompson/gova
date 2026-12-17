import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import (
    depends_jwt,
    get_moderator_action_service,
)
from core.db.session import get_db_session_dep
from moderator.action.enums import ActionStatus
from moderator.action.schema import ActionResponse, PaginatedActionResponse
from moderator.action.service import ModeratorActionService
from security.jwt.schema import JWTPayload

router = APIRouter(prefix="/api/v1", tags=["Moderator Actions"])


def _parse_statuses(raw: list[str] | None) -> list[ActionStatus] | None:
    if not raw:
        return None
    statuses: list[ActionStatus] = []
    for value in raw:
        for part in value.split(","):
            part = part.strip()
            if not part:
                continue
            try:
                converted = ActionStatus(part)
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Invalid action status: {part}",
                ) from exc
            if converted == ActionStatus.EXECUTING:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail="Invalid action status: executing",
                )
            statuses.append(converted)
    return statuses or None


@router.get(
    "/moderators/{moderator_id}/actions",
    response_model=PaginatedActionResponse,
)
async def list_moderator_actions(
    moderator_id: uuid.UUID,
    status: list[str] | None = Query(None),
    page: int = Query(1, ge=1),
    limit: int = Query(50, ge=1, le=100),
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: ModeratorActionService = Depends(get_moderator_action_service),
):
    actions, has_next = await service.list(
        moderator_id,
        jwt.sub,
        db_sess,
        statuses=_parse_statuses(status),
        page=page,
        limit=limit,
    )
    return PaginatedActionResponse(
        page=page,
        size=limit,
        has_next=has_next,
        data=actions,
    )


@router.get("/actions/{action_id}", response_model=ActionResponse)
async def get_moderator_action(
    action_id: uuid.UUID,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: ModeratorActionService = Depends(get_moderator_action_service),
):
    return await service.get(action_id, jwt.sub, db_sess)


@router.post(
    "/actions/{action_id}/approve",
    response_model=ActionResponse,
    status_code=status.HTTP_202_ACCEPTED,
)
async def approve_moderator_action(
    action_id: uuid.UUID,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: ModeratorActionService = Depends(get_moderator_action_service),
):
    return await service.approve(action_id, jwt.sub, db_sess)


@router.post(
    "/actions/{action_id}/reject",
    response_model=ActionResponse,
)
async def reject_moderator_action(
    action_id: uuid.UUID,
    jwt: JWTPayload = Depends(depends_jwt),
    db_sess: AsyncSession = Depends(get_db_session_dep),
    service: ModeratorActionService = Depends(get_moderator_action_service),
):
    return await service.reject(action_id, jwt.sub, db_sess)
