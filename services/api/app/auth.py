"""Admin auth: Bearer admin JWT (scope "admin") from /v1/admin/auth/login.

Roles: "editor" maintains fee rules and review queues; "admin" can also change data
source compliance flags and manage admin users.
"""

from typing import Annotated

from fastapi import Depends, Header

from app.admin.service import AdminPrincipal, decode_admin_token
from app.errors import ApiError


async def current_admin(authorization: Annotated[str | None, Header()] = None) -> AdminPrincipal:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise ApiError(401, "unauthorized", "admin token required")
    return decode_admin_token(authorization.split(" ", 1)[1].strip())


async def require_admin(admin: Annotated[AdminPrincipal, Depends(current_admin)]) -> str:
    """Any admin-console user (editor or admin). Returns the audit actor."""
    return admin.actor


async def require_admin_role(admin: Annotated[AdminPrincipal, Depends(current_admin)]) -> str:
    if admin.role != "admin":
        raise ApiError(403, "forbidden", "this needs the admin role")
    return admin.actor


Editor = Annotated[str, Depends(require_admin)]
AdminOnly = Annotated[str, Depends(require_admin_role)]
Principal = Annotated[AdminPrincipal, Depends(current_admin)]
