"""Build the outbound URL for a platform.

`deep_link_template` may use `{web_url}` and `{click_ref}`. When the platform has an affiliate
network configured, the link is wrapped by that network (Prompt 17); otherwise the plain link
is returned. Links never carry the user's identity, only an opaque click reference.
"""

from __future__ import annotations

import secrets
from urllib.parse import urlsplit

from app.db.models import Platform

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
    """Hook for Prompt 17. Returns (url, network actually used)."""
    return url, None


def outbound_link(platform: Platform, click_ref: str) -> tuple[str, str | None]:
    return wrap_affiliate(plain_link(platform, click_ref), platform.affiliate_network, click_ref)
