from pydantic import BaseModel

from notiflow.domain.models import RawNotification, TriageDecision


class StoredNotification(BaseModel):
    """Association en RAM d'une notification reçue et de sa décision de tri."""

    notification: RawNotification
    decision: TriageDecision


class InMemoryNotificationStore:
    """Stockage volatil borné en RAM, purgé intégralement à la fermeture."""

    def __init__(self, max_items: int = 200, max_seen_ids: int = 1000) -> None:
        self._max_items = max_items
        self._max_seen_ids = max_seen_ids
        self._items: dict[str, StoredNotification] = {}
        self._seen_ids: dict[str, None] = {}

    def is_duplicate(self, notification_id: str) -> bool:
        """Vérifie si l'identifiant Windows a déjà été ingéré durant la session."""
        return notification_id in self._seen_ids

    def mark_seen(self, notification_id: str) -> None:
        """Enregistre un identifiant comme traité avec éviction FIFO si plein."""
        if len(self._seen_ids) >= self._max_seen_ids and notification_id not in self._seen_ids:
            oldest_id = next(iter(self._seen_ids))
            del self._seen_ids[oldest_id]
        self._seen_ids[notification_id] = None

    def save(self, notification: RawNotification, decision: TriageDecision) -> None:
        """Conserve la notification et sa décision en RAM jusqu'à la fin de session."""
        self.mark_seen(notification.id)
        if len(self._items) >= self._max_items and notification.id not in self._items:
            oldest_key = next(iter(self._items))
            del self._items[oldest_key]
        self._items[notification.id] = StoredNotification(
            notification=notification,
            decision=decision,
        )

    def get(self, notification_id: str) -> StoredNotification | None:
        return self._items.get(notification_id)

    def list_all(self) -> list[StoredNotification]:
        """Retourne les notifications en RAM de la plus récente à la plus ancienne."""
        return list(reversed(self._items.values()))

    def remove(self, notification_id: str) -> bool:
        return self._items.pop(notification_id, None) is not None

    def purge(self) -> None:
        """Efface toutes les données sensibles de la RAM (appelé à l'arrêt)."""
        self._items.clear()
        self._seen_ids.clear()
