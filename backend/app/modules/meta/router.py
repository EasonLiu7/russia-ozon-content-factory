from typing import Annotated

from fastapi import APIRouter, Depends

from app.core.config import Settings
from app.modules.accounts.router import get_request_settings
from app.modules.meta.schemas import BuildIdentity

meta_router = APIRouter()


@meta_router.get("/build", response_model=BuildIdentity)
def build_identity(
    settings: Annotated[Settings, Depends(get_request_settings)],
) -> BuildIdentity:
    return BuildIdentity(
        git_sha=settings.build_git_sha,
        version=settings.build_version,
        channel=settings.build_channel,
    )
