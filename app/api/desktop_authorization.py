"""Non-data endpoint used to verify Electron-owned workspace authorization."""

from fastapi import APIRouter, Depends, Response

from app.core.security import workspace_capability_dependency


router = APIRouter(prefix="/api/desktop/workspaces", tags=["desktop-security"])


@router.post(
    "/{workspace_id}/authorization-check/{operation}",
    status_code=204,
    include_in_schema=False,
)
async def check_workspace_authorization(
    _: None = Depends(workspace_capability_dependency()),
) -> Response:
    return Response(status_code=204)
