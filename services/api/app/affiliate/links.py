"""Build the outbound URL for a platform.

`deep_link_template` may use `{web_url}` and `{click_ref}`. When the platform has an active
row in `affiliate_programs` and that network is configured, the link is wrapped by the network
with `sub_id = click_ref`; otherwise the plain link is returned. Links never carry the user's
identity, only an opaque click reference.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from app.affiliate.networks import registry
from app.config import get_settings
from app.db.models import AffiliateProgram, Platform

ALLOWED_SCHEMES = ("https",)


def new_click_ref() -> str:
    return secrets.token_urlsafe(18)


def plain_link(platform: Platform, click_ref: str) -> str:
    template = platform.deep_link_template or "{web_url}"
    url = template.replace("{web_url}", platform.web_url).replace("{click_ref}", click_ref)
    if urlsplit(url).scheme not in ALLOWED_SCHEMES:
        # A malformed template must not send users somewhere unexpected.
        return platform.web_url
    return url


def wrap_affiliate(url: str, network: str | None, click_ref: str) -> tuple[str, str | None]:
    """Returns (url, network actually used). Unknown or unconfigured network: plain link."""
    if not network:
        return url, None
    net = registry(get_settings()).get(network)
    if net is None or not net.configured:
        return url, None
    wrapped = net.wrap(url, click_ref)
    if urlsplit(wrapped).scheme not in ALLOWED_SCHEMES:
        return url, None
    return wrapped, network


async def outbound_link(
    session: AsyncSession, platform: Platform, click_ref: str
) -> tuple[str, str | None]:
    program = await session.get(AffiliateProgram, platform.id)
    network = program.network if program is not None and program.active else None
    return wrap_affiliate(plain_link(platform, click_ref), network, click_ref)
