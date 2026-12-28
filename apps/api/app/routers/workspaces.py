from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from ..config import settings
from ..database import AuditLog, User, Workspace, WorkspaceMember, get_session
from ..schemas import (
    AuditLogOut,
    WorkspaceCreate,
    WorkspaceMemberInvite,
    WorkspaceMemberOut,
    WorkspaceOut,
)
from ..services.auth import (
    ROLE_RANK,
    AuthUser,
    _slugify,
    ensure_default_workspace,
    record_audit_log,
    require_workspace_role,
)
from ..services.quotas import enforce_resource_quota
from ..services.rate_limit import limit_read_requests

router = APIRouter(prefix="/api/v1", tags=["workspaces"])


def _require_authenticated(user: AuthUser) -> None:
    if not user.is_authenticated:
        raise HTTPException(status_code=401, detail="Sign in required for workspace management.")


@router.get("/workspaces", response_model=list[WorkspaceOut])
async def list_workspaces(
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    _require_authenticated(user)
    db_user = await session.get(User, user.id)
    if db_user:
        await ensure_default_workspace(session, db_user)
        await session.commit()

    rows = (
        await session.execute(
            select(Workspace, WorkspaceMember.role)
            .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
            .where(WorkspaceMember.user_id == user.id)
            .order_by(Workspace.created_at)
        )
    ).all()
    return [
        WorkspaceOut(
            id=ws.id,
            name=ws.name,
            slug=ws.slug,
            owner_id=ws.owner_id,
            role=role,
            default_model=ws.default_model,
            created_at=ws.created_at,
        )
        for ws, role in rows
    ]


@router.post("/workspaces", response_model=WorkspaceOut, status_code=201)
async def create_workspace(
    payload: WorkspaceCreate,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    _require_authenticated(user)
    await enforce_resource_quota(
        session,
        model=Workspace,
        owner_column=Workspace.owner_id,
        user_id=user.id,
        limit=settings.quota_max_workspaces_per_user,
        label="projects",
    )
    ws = Workspace(
        name=payload.name.strip(),
        slug=_slugify(payload.name),
        owner_id=user.id,
        default_model=payload.default_model,
    )
    session.add(ws)
    await session.flush()
    session.add(WorkspaceMember(workspace_id=ws.id, user_id=user.id, role="owner"))
    await record_audit_log(
        session,
        action="workspace.create",
        resource_type="workspace",
        user_id=user.id,
        workspace_id=ws.id,
        resource_id=ws.id,
        metadata={"name": ws.name},
    )
    await session.commit()
    await session.refresh(ws)
    return WorkspaceOut(
        id=ws.id,
        name=ws.name,
        slug=ws.slug,
        owner_id=ws.owner_id,
        role="owner",
        default_model=ws.default_model,
        created_at=ws.created_at,
    )


@router.get("/workspaces/{workspace_id}/members", response_model=list[WorkspaceMemberOut])
async def list_workspace_members(
    workspace_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    _require_authenticated(user)
    await require_workspace_role(session, workspace_id, user.id, min_role="viewer")
    rows = (
        await session.execute(
            select(WorkspaceMember, User)
            .join(User, User.id == WorkspaceMember.user_id)
            .where(WorkspaceMember.workspace_id == workspace_id)
            .order_by(WorkspaceMember.created_at)
        )
    ).all()
    return [
        WorkspaceMemberOut(
            id=member.id,
            workspace_id=member.workspace_id,
            user_id=member.user_id,
            email=u.email,
            display_name=u.display_name,
            role=member.role,
            created_at=member.created_at,
        )
        for member, u in rows
    ]


@router.post("/workspaces/{workspace_id}/members", response_model=WorkspaceMemberOut, status_code=201)
async def add_workspace_member(
    workspace_id: str,
    payload: WorkspaceMemberInvite,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    _require_authenticated(user)
    actor = await require_workspace_role(session, workspace_id, user.id, min_role="admin")
    role = payload.role.strip().lower()
    if role not in {"admin", "member", "viewer"}:
        raise HTTPException(status_code=400, detail="Role must be one of: admin, member, viewer.")
    if role == "admin" and actor.role != "owner":
        raise HTTPException(status_code=403, detail="Only the workspace owner can assign admin role.")

    target_user = await session.scalar(select(User).where(User.email == payload.email.strip().lower()))
    if not target_user:
        raise HTTPException(status_code=404, detail="No registered user found with that email.")

    existing = await session.scalar(
        select(WorkspaceMember).where(
            WorkspaceMember.workspace_id == workspace_id,
            WorkspaceMember.user_id == target_user.id,
        )
    )
    if existing:
        if existing.role == "owner":
            raise HTTPException(status_code=400, detail="Cannot change the workspace owner's role.")
        existing.role = role
        member = existing
    else:
        member = WorkspaceMember(workspace_id=workspace_id, user_id=target_user.id, role=role)
        session.add(member)

    await record_audit_log(
        session,
        action="workspace.member_set",
        resource_type="workspace_member",
        user_id=user.id,
        workspace_id=workspace_id,
        resource_id=target_user.id,
        metadata={"email": target_user.email, "role": role},
    )
    await session.commit()
    await session.refresh(member)
    return WorkspaceMemberOut(
        id=member.id,
        workspace_id=member.workspace_id,
        user_id=member.user_id,
        email=target_user.email,
        display_name=target_user.display_name,
        role=member.role,
        created_at=member.created_at,
    )


@router.get("/workspaces/{workspace_id}/audit-logs", response_model=list[AuditLogOut])
async def get_workspace_audit_logs(
    workspace_id: str,
    session: AsyncSession = Depends(get_session),
    user: AuthUser = Depends(limit_read_requests),
):
    _require_authenticated(user)
    await require_workspace_role(session, workspace_id, user.id, min_role="admin")
    rows = await session.scalars(
        select(AuditLog)
        .where(AuditLog.workspace_id == workspace_id)
        .order_by(AuditLog.created_at.desc())
        .limit(100)
    )
    return list(rows)
