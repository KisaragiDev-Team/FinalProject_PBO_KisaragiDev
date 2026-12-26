"""Notification service: composes one or more notification channel providers."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Iterable

from ..core.exceptions import NotificationError
from ..domain.interfaces import BaseNotificationProvider
from ..domain.models import Notification


class NotificationManager:
    """Broadcast a :class:`Notification` to every registered channel.

    Failures are captured per channel and stored in ``last_errors`` so callers
    can report them without aborting delivery to other channels.  Error
    messages are produced by providers and never contain tokens.
    """

    def __init__(self, channels: Iterable[BaseNotificationProvider] | None = None) -> None:
        self._channels: list[BaseNotificationProvider] = []
        self._last_errors: list[dict] = []
        for channel in channels or ():
            self.add_channel(channel)

    @property
    def channels(self) -> tuple[BaseNotificationProvider, ...]:
        return tuple(self._channels)

    @property
    def channel_names(self) -> list[str]:
        return [channel.name for channel in self._channels]

    @property
    def last_errors(self) -> tuple[dict, ...]:
        return tuple(self._last_errors)

    def add_channel(self, channel: BaseNotificationProvider) -> None:
        if not isinstance(channel, BaseNotificationProvider):
            raise TypeError("channel must implement BaseNotificationProvider")
        if any(existing.name == channel.name for existing in self._channels):
            raise ValueError(f"notification channel already registered: {channel.name}")
        self._channels.append(channel)

    def broadcast(self, notification: Notification) -> dict[str, bool]:
        if not self._channels:
            self._last_errors.append(
                {
                    "at": datetime.now(timezone.utc).isoformat(),
                    "key": notification.key,
                    "error": "no notification channels configured",
                }
            )
            return {}
        results: dict[str, bool] = {}
        for channel in self._channels:
            try:
                results[channel.name] = bool(channel.send(notification))
            except NotificationError as exc:
                results[channel.name] = False
                self._last_errors.append(
                    {
                        "at": datetime.now(timezone.utc).isoformat(),
                        "key": notification.key,
                        "channel": channel.name,
                        "error": str(exc),
                    }
                )
                self._last_errors = self._last_errors[-10:]
        return results
