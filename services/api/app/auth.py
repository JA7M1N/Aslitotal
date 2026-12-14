"""Interim admin auth: shared token in X-Admin-Token. Replaced by admin JWT scopes in Prompt 16."""

import hmac
from typing import Annotated

from fastapi import Header

from app.config import get_settings
from app.errors import ApiError


async def require_admin(x_admin_token: Annotated[str | None, Header()] = None) -> str:
    expected = get_settings().admin_api_token
    if not expected or not x_admin_token or not hmac.compare_digest(x_admin_token, expected):
        raise ApiError(401, "unauthorized", "admin token required")
    return "admin"
