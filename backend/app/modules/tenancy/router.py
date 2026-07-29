from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.accounts.models import Account
from app.modules.accounts.router import ApiError, get_database_session
from app.modules.audit.service import AuditEventDraft, AuditService
from app.core.security import normalize_email
from app.modules.tenancy.dependencies import require_tenant_capability
from app.modules.tenancy.models import (
    MembershipStatus,
    OrganizationInvitation,
    OrganizationMembership,
    OrganizationRole,
)
from app.modules.tenancy.service import TenantContext


tenancy_router = APIRouter()
AssignableRole = Literal["admin", "operator", "reviewer", "publisher", "viewer"]


class MemberView(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    account_id: UUID
    email: str
    role: OrganizationRole
    status: MembershipStatus


class InvitationCreate(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    role: AssignableRole


class InvitationView(BaseModel):
    id: UUID
    email: str
    role: OrganizationRole
    status: str
    expires_at: datetime
    invitation_token: str | None = None


class MembershipUpdate(BaseModel):
    status: Literal["frozen"]


def _member_not_found() -> ApiError:
    return ApiError(status_code=404, code="RESOURCE_NOT_FOUND", message="资源不存在")


@tenancy_router.get("/current/members", response_model=list[MemberView])
def list_members(
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("member:manage"))
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> list[MemberView]:
    rows = session.execute(
        select(OrganizationMembership, Account.email_normalized)
        .join(Account, Account.id == OrganizationMembership.account_id)
        .where(OrganizationMembership.organization_id == context.organization_id)
        .order_by(Account.email_normalized)
    )
    return [
        MemberView(
            account_id=membership.account_id,
            email=email,
            role=membership.role,
            status=membership.status,
        )
        for membership, email in rows
    ]


@tenancy_router.patch(
    "/current/members/{account_id}",
    response_model=MemberView,
)
def freeze_member(
    account_id: UUID,
    payload: MembershipUpdate,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("member:manage"))
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> MemberView:
    del payload
    membership = session.scalar(
        select(OrganizationMembership)
        .where(
            OrganizationMembership.organization_id == context.organization_id,
            OrganizationMembership.account_id == account_id,
        )
        .with_for_update()
    )
    if (
        membership is None
        or membership.role is OrganizationRole.OWNER
        or membership.account_id == context.account_id
    ):
        raise _member_not_found()
    membership.status = MembershipStatus.FROZEN
    email = session.scalar(select(Account.email_normalized).where(Account.id == account_id))
    if email is None:
        raise _member_not_found()
    AuditService().append(
        session,
        AuditEventDraft(
            actor_id=context.account_id,
            action="organization.member.frozen",
            entity_type="organization_membership",
            entity_id=str(account_id),
            request_id=request.state.request_id,
            before={"status": MembershipStatus.ACTIVE.value},
            after={"status": MembershipStatus.FROZEN.value},
            context={"organization_id": str(context.organization_id)},
        ),
    )
    session.flush()
    return MemberView(
        account_id=membership.account_id,
        email=email,
        role=membership.role,
        status=membership.status,
    )


@tenancy_router.get(
    "/current/invitations",
    response_model=list[InvitationView],
    response_model_exclude_none=True,
)
def list_invitations(
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("member:manage"))
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> list[InvitationView]:
    now = datetime.now(UTC)
    invitations = session.scalars(
        select(OrganizationInvitation)
        .where(OrganizationInvitation.organization_id == context.organization_id)
        .order_by(OrganizationInvitation.expires_at.desc())
    )
    return [_invitation_view(item, now=now) for item in invitations]


@tenancy_router.post(
    "/current/invitations",
    response_model=InvitationView,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
def create_invitation(
    payload: InvitationCreate,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("member:manage"))
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> InvitationView:
    try:
        email = normalize_email(payload.email)
    except ValueError as error:
        raise ApiError(
            status_code=422,
            code="INVITATION_EMAIL_INVALID",
            message="邀请邮箱格式无效",
        ) from error
    raw_token = secrets.token_urlsafe(32)
    invitation = OrganizationInvitation(
        id=uuid4(),
        organization_id=context.organization_id,
        email_normalized=email,
        role=OrganizationRole(payload.role),
        token_digest=hashlib.sha256(raw_token.encode()).hexdigest(),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    session.add(invitation)
    AuditService().append(
        session,
        AuditEventDraft(
            actor_id=context.account_id,
            action="organization.invitation.created",
            entity_type="organization_invitation",
            entity_id=str(invitation.id),
            request_id=request.state.request_id,
            before=None,
            after={"email": email, "role": invitation.role.value},
            context={"organization_id": str(context.organization_id)},
        ),
    )
    session.flush()
    view = _invitation_view(invitation, now=datetime.now(UTC))
    return view.model_copy(update={"invitation_token": raw_token})


@tenancy_router.delete(
    "/current/invitations/{invitation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    response_model=None,
)
def revoke_invitation(
    invitation_id: UUID,
    request: Request,
    context: Annotated[
        TenantContext, Depends(require_tenant_capability("member:manage"))
    ],
    session: Annotated[Session, Depends(get_database_session)],
) -> Response:
    invitation = session.scalar(
        select(OrganizationInvitation)
        .where(
            OrganizationInvitation.organization_id == context.organization_id,
            OrganizationInvitation.id == invitation_id,
        )
        .with_for_update()
    )
    if invitation is None:
        raise _member_not_found()
    if invitation.revoked_at is None:
        invitation.revoked_at = datetime.now(UTC)
        AuditService().append(
            session,
            AuditEventDraft(
                actor_id=context.account_id,
                action="organization.invitation.revoked",
                entity_type="organization_invitation",
                entity_id=str(invitation.id),
                request_id=request.state.request_id,
                before={"status": _invitation_status(invitation, now=datetime.now(UTC))},
                after={"status": "revoked"},
                context={"organization_id": str(context.organization_id)},
            ),
        )
        session.flush()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _invitation_status(invitation: OrganizationInvitation, *, now: datetime) -> str:
    if invitation.revoked_at is not None:
        return "revoked"
    if invitation.accepted_at is not None:
        return "accepted"
    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    return "expired" if expires_at <= now else "pending"


def _invitation_view(
    invitation: OrganizationInvitation, *, now: datetime
) -> InvitationView:
    return InvitationView(
        id=invitation.id,
        email=invitation.email_normalized,
        role=invitation.role,
        status=_invitation_status(invitation, now=now),
        expires_at=invitation.expires_at,
    )
