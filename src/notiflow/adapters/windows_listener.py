import asyncio
from contextlib import suppress
import re
from typing import Any

from notiflow.domain.models import RawNotification, SourceDiagnostic
from notiflow.ports.interfaces import NotificationCallback


_HIDDEN_PREVIEW_PATTERNS = (
    r"^nouveau(x)? message(s)?$",
    r"^new message(s)?$",
    r"^\d+\s+nouveau(x)? message(s)?$",
    r"^\d+\s+new message(s)?$",
    r"^contenu masqué$",
    r"^hidden content$",
    r"^notification$",
)

_COMMON_APPS = [
    "WhatsApp",
    "Microsoft Teams",
    "Discord",
    "Google Chrome",
    "Microsoft Edge",
    "Outlook",
    "Slack",
]


def detect_has_preview(title: str, body: str) -> bool:
    """Détermine si la notification contient un vrai texte exploitable par l'IA."""
    clean_body = body.strip().lower()
    if not clean_body:
        return False
    for pattern in _HIDDEN_PREVIEW_PATTERNS:
        if re.match(pattern, clean_body):
            return False
    return True


def parse_winrt_notification(item: Any) -> RawNotification | None:
    """Convertit un objet UserNotification WinRT en RawNotification normalisée."""
    try:
        from winrt.windows.ui.notifications import KnownNotificationBindings
    except ImportError:
        return None

    notif_id = str(getattr(item, "id", ""))
    if not notif_id:
        return None

    app_name = "Application inconnue"
    with suppress(Exception):
        app_name = item.app_info.display_info.display_name or app_name

    texts: list[str] = []
    with suppress(Exception):
        binding = item.notification.visual.get_binding(
            KnownNotificationBindings.toast_generic
        )
        if binding:
            texts = [t.text.strip() for t in binding.get_text_elements() if t.text and t.text.strip()]

    title = texts[0] if len(texts) >= 1 else ""
    body = " — ".join(texts[1:]) if len(texts) >= 2 else ""

    return RawNotification(
        id=notif_id,
        app_name=app_name,
        title=title,
        body=body,
        has_preview=detect_has_preview(title, body),
    )


class WindowsNotificationSource:
    """Adaptateur Windows lisant le Centre de notifications via WinRT."""

    def __init__(self, poll_interval_seconds: float = 1.0) -> None:
        self._poll_interval = poll_interval_seconds
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._known_ids: set[str] = set()

    def _get_listener(self) -> Any:
        from winrt.windows.ui.notifications.management import UserNotificationListener

        return UserNotificationListener.current

    async def _ensure_access(self, listener: Any) -> bool:
        from winrt.windows.ui.notifications.management import (
            UserNotificationListenerAccessStatus,
        )

        status = await listener.request_access_async()
        return status == UserNotificationListenerAccessStatus.ALLOWED

    async def _fetch_toasts(self, listener: Any) -> list[RawNotification]:
        from winrt.windows.ui.notifications import NotificationKinds

        raw_items = await listener.get_notifications_async(NotificationKinds.TOAST)
        parsed: list[RawNotification] = []
        for item in raw_items:
            notif = parse_winrt_notification(item)
            if notif is not None:
                parsed.append(notif)
        return parsed

    async def start(self, on_notification: NotificationCallback) -> None:
        """Démarre l'écoute des nouvelles notifications Windows."""
        if self._running:
            return

        listener = self._get_listener()
        if not await self._ensure_access(listener):
            raise PermissionError(
                "Accès aux notifications refusé par Windows. "
                "Activez l'autorisation dans Paramètres > Confidentialité et sécurité > Notifications."
            )

        # Snapshot initial : on ignore les notifications déjà présentes avant le démarrage
        existing = await self._fetch_toasts(listener)
        self._known_ids = {n.id for n in existing}

        self._running = True
        self._task = asyncio.create_task(self._poll_loop(listener, on_notification))

    async def _poll_loop(
        self, listener: Any, on_notification: NotificationCallback
    ) -> None:
        while self._running:
            with suppress(Exception):
                current_toasts = await self._fetch_toasts(listener)
                current_ids = {n.id for n in current_toasts}

                for notif in current_toasts:
                    if notif.id not in self._known_ids:
                        self._known_ids.add(notif.id)
                        await on_notification(notif)

                # Nettoie les IDs fermés par l'utilisateur pour borner la mémoire
                self._known_ids.intersection_update(current_ids)

            await asyncio.sleep(self._poll_interval)

    async def stop(self) -> None:
        """Arrête proprement la boucle d'écoute."""
        self._running = False
        if self._task and not self._task.done():
            self._task.cancel()
            with suppress(asyncio.CancelledError):
                await self._task
        self._task = None
        self._known_ids.clear()

    async def run_diagnostic(self, expected_services: list[str]) -> list[SourceDiagnostic]:
        """Vérifie quels services attendus remontent réellement dans Windows."""
        try:
            listener = self._get_listener()
            allowed = await self._ensure_access(listener)
        except Exception as exc:
            return [
                SourceDiagnostic(
                    service_name=service,
                    status="not_detected",
                    hint=f"Erreur d'accès WinRT : {exc}",
                )
                for service in expected_services
            ]

        if not allowed:
            return [
                SourceDiagnostic(
                    service_name=service,
                    status="not_detected",
                    hint="Autorisation Windows refusée (Paramètres > Confidentialité > Notifications).",
                )
                for service in expected_services
            ]

        current_toasts = await self._fetch_toasts(listener)
        results: list[SourceDiagnostic] = []

        for service in expected_services:
            needle = service.lower().strip()
            # Gmail passe souvent par le navigateur sous Windows
            aliases = {needle}
            if needle == "gmail":
                aliases.update({"chrome", "edge", "firefox", "brave", "outlook"})

            matched = [
                n
                for n in current_toasts
                if any(alias in n.app_name.lower() for alias in aliases)
            ]

            if not matched:
                results.append(
                    SourceDiagnostic(
                        service_name=service,
                        status="not_detected",
                        hint=f"Aucune notification reçue pour {service}. Vérifie que ses notifications Windows/navigateur sont activées.",
                    )
                )
            elif any(n.has_preview for n in matched):
                results.append(
                    SourceDiagnostic(
                        service_name=service,
                        status="connected",
                        hint=f"Connecté ({matched[-1].app_name}) avec aperçu du contenu actif.",
                    )
                )
            else:
                results.append(
                    SourceDiagnostic(
                        service_name=service,
                        status="hidden_preview",
                        hint=f"Notifications détectées sur {matched[-1].app_name}, mais l'aperçu du message est masqué dans l'application.",
                    )
                )

        return results

    async def list_detected_apps(self) -> list[str]:
        """Fusionne les applications détectées dans le Centre Windows avec les apps courantes."""
        discovered: set[str] = set(_COMMON_APPS)
        with suppress(Exception):
            listener = self._get_listener()
            if await self._ensure_access(listener):
                toasts = await self._fetch_toasts(listener)
                for toast in toasts:
                    if toast.app_name and toast.app_name != "Application inconnue":
                        discovered.add(toast.app_name.strip())
        return sorted(discovered, key=str.lower)
