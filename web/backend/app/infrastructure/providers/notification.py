"""Notification channel providers."""

from __future__ import annotations

import json
import pathlib
import urllib.error
import urllib.parse
import urllib.request

from ...core.exceptions import NotificationError
from ...domain.interfaces import BaseNotificationProvider
from ...domain.models import Notification


def _sanitize(text: str, secret: str) -> str:
    if secret:
        text = text.replace(secret, "<token-disembunyikan>")
    return text[:300]


class TelegramNotificationProvider(BaseNotificationProvider):
    """Send notifications through the Telegram Bot API.

    The bot token is only stored in memory and never included in raised
    messages or logs.  Network I/O is isolated in this provider so tests can
    replace it with a fake implementation.
    """

    def __init__(
        self,
        token: str,
        chat_id: str,
        *,
        silent: bool = False,
        timeout: float = 15.0,
        endpoint: str = "https://api.telegram.org",
    ) -> None:
        if not token or not chat_id:
            raise NotificationError("TELEGRAM_BOT_TOKEN dan TELEGRAM_CHAT_ID wajib diisi")
        self._token = token
        self._chat_id = chat_id
        self._silent = silent
        self._timeout = timeout
        self._endpoint = endpoint.rstrip("/")

    @property
    def name(self) -> str:
        return "telegram"

    @classmethod
    def from_env_file(cls, path: pathlib.Path) -> "TelegramNotificationProvider":
        try:
            text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise NotificationError("konfigurasi Telegram tidak dapat dibaca") from exc
        values: dict[str, str] = {}
        for raw in text.splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            values[key.strip()] = value.strip().strip("'\"")
        return cls(
            values.get("TELEGRAM_BOT_TOKEN", ""),
            values.get("TELEGRAM_CHAT_ID", ""),
            silent=values.get("TELEGRAM_SILENT", "false").lower() in {"1", "true", "yes"},
        )

    def send(self, notification: Notification) -> bool:
        if not notification.message.strip():
            raise NotificationError("pesan notifikasi kosong")
        url = f"{self._endpoint}/bot{self._token}/sendMessage"
        payload = urllib.parse.urlencode(
            {
                "chat_id": self._chat_id,
                "text": notification.message,
                "disable_web_page_preview": "true",
                "disable_notification": "true" if self._silent else "false",
            }
        ).encode()
        request = urllib.request.Request(url, data=payload, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self._timeout) as response:
                body = json.load(response)
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                detail = exc.read().decode("utf-8", "replace")
            except OSError:
                detail = ""
            raise NotificationError(
                f"Telegram HTTP {exc.code}: {_sanitize(detail, self._token)}"
            ) from None
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            raise NotificationError(
                f"Telegram tidak dapat dihubungi: {_sanitize(type(exc).__name__, self._token)}"
            ) from None
        if not isinstance(body, dict) or not body.get("ok"):
            raise NotificationError("Telegram menolak pesan")
        return True


class ConsoleNotificationProvider(BaseNotificationProvider):
    """Development/test channel that prints to the console."""

    def __init__(self, sink=None) -> None:
        self._sink = sink or (lambda line: print(line, flush=True))

    @property
    def name(self) -> str:
        return "console"

    def send(self, notification: Notification) -> bool:
        self._sink(f"[notify:{notification.key}] {notification.message}")
        return True
