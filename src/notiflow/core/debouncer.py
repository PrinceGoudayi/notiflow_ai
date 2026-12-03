import asyncio
from collections import defaultdict

from notiflow.domain.models import RawNotification
from notiflow.ports.interfaces import NotificationCallback


class ConversationDebouncer:
    """Regroupe les rafales de messages d'une même conversation sur une fenêtre glissante."""

    def __init__(
        self,
        on_flush: NotificationCallback,
        delay_seconds: float = 2.0,
    ) -> None:
        self._on_flush = on_flush
        self._delay = delay_seconds
        self._buffers: dict[str, list[RawNotification]] = defaultdict(list)
        self._tasks: dict[str, asyncio.Task[None]] = {}

    async def push(self, notification: RawNotification) -> None:
        """Ajoute une notification au tampon et réinitialise le minuteur de la conversation."""
        key = notification.conversation_key
        self._buffers[key].append(notification)

        existing_task = self._tasks.get(key)
        if existing_task and not existing_task.done():
            existing_task.cancel()

        self._tasks[key] = asyncio.create_task(self._delayed_flush(key))

    async def _delayed_flush(self, key: str) -> None:
        try:
            await asyncio.sleep(self._delay)
            await self.flush_key(key)
        except asyncio.CancelledError:
            return

    async def flush_key(self, key: str) -> None:
        """Fusionne les messages en attente pour cette conversation et déclenche le tri."""
        self._tasks.pop(key, None)
        batch = self._buffers.pop(key, [])
        if not batch:
            return

        latest = batch[-1]
        merged_body = "\n".join(item.body for item in batch if item.body.strip())
        merged = RawNotification(
            id=latest.id,
            app_name=latest.app_name,
            title=latest.title,
            body=merged_body,
            has_preview=any(item.has_preview for item in batch),
            received_at=latest.received_at,
        )
        await self._on_flush(merged)

    async def stop(self) -> None:
        """Annule proprement tous les minuteurs en cours et vide les tampons."""
        for task in self._tasks.values():
            if not task.done():
                task.cancel()
        if self._tasks:
            await asyncio.gather(*self._tasks.values(), return_exceptions=True)
        self._tasks.clear()
        self._buffers.clear()
