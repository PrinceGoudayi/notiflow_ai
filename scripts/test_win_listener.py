import asyncio
from winrt.windows.ui.notifications import (
    KnownNotificationBindings,
    NotificationKinds,
)
from winrt.windows.ui.notifications.management import (
    UserNotificationListener,
    UserNotificationListenerAccessStatus,
)


async def main() -> None:
    try:
        listener = UserNotificationListener.current
        status = await listener.request_access_async()
    except OSError as exc:
        print(f"[BLOQUÉ PAR WINDOWS] Identité de package manquante : {exc}")
        return

    print(f"Statut d'accès Windows : {status.name}")
    if status != UserNotificationListenerAccessStatus.ALLOWED:
        print("Accès refusé. Vérifie Paramètres > Confidentialité et sécurité > Notifications.")
        return

    notifications = await listener.get_notifications_async(NotificationKinds.TOAST)
    print(f"{len(notifications)} notification(s) détectée(s) dans le centre Windows :\n")

    for item in notifications:
        app_name = "Inconnue"
        try:
            app_name = item.app_info.display_info.display_name
        except Exception:
            pass

        texts: list[str] = []
        try:
            binding = item.notification.visual.get_binding(
                KnownNotificationBindings.toast_generic
            )
            if binding:
                texts = [t.text for t in binding.get_text_elements() if t.text]
        except Exception:
            pass

        print(f"- [{app_name}] {' | '.join(texts)}")


if __name__ == "__main__":
    asyncio.run(main())