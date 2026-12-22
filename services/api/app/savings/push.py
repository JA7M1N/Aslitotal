"""Push notifications through Expo's push service. Message text never carries item names
for the monthly report, and never any address or order id."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

from app.config import get_settings

log = logging.getLogger(__name__)
EXPO_PUSH_URL = "https://exp.host/--/api/v2/push/send"


@dataclass(frozen=True)
class PushMessage:
    token: str
    title: str
    body: str
    data: dict[str, Any] = field(default_factory=dict)


class PushSender(Protocol):
    async def send(self, messages: list[PushMessage]) -> int: ...


class LogPushSender:
    """Local/test sender: records messages instead of sending them."""

    def __init__(self) -> None:
        self.sent: list[PushMessage] = []

    async def send(self, messages: list[PushMessage]) -> int:
        self.sent.extend(messages)
        for m in messages:
            log.info("push (not sent, PUSH_ENABLED=false): %s", m.title)
        return len(messages)


class ExpoPushSender:
    def __init__(self, access_token: str | None = None, timeout: float = 10.0) -> None:
        self._headers = {"Accept": "application/json", "Content-Type": "application/json"}
        if access_token:
            self._headers["Authorization"] = f"Bearer {access_token}"
        self._timeout = timeout

    async def send(self, messages: list[PushMessage]) -> int:
        sent = 0
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            for i in range(0, len(messages), 100):  # Expo accepts up to 100 per request
                batch = messages[i : i + 100]
                body = [
                    {"to": m.token, "title": m.title, "body": m.body, "data": m.data, "sound": None}
                    for m in batch
                ]
                r = await client.post(EXPO_PUSH_URL, json=body, headers=self._headers)
                if r.status_code >= 400:
                    log.warning("expo push failed: HTTP %s", r.status_code)
                    continue
                sent += sum(1 for t in r.json().get("data", []) if t.get("status") == "ok")
        return sent


_log_sender = LogPushSender()


def get_push_sender() -> PushSender:
    s = get_settings()
    if s.push_enabled:
        return ExpoPushSender(s.expo_access_token or None)
    return _log_sender
