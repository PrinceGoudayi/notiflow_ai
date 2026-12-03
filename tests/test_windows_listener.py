import asyncio

from notiflow.adapters.windows_listener import (
    WindowsNotificationSource,
    detect_has_preview,
)
from notiflow.domain.models import RawNotification


def test_detect_has_preview() -> None:
    assert detect_has_preview("Alice", "Le serveur est tombé") is True
    assert detect_has_preview("WhatsApp", "Nouveau message") is False
    assert detect_has_preview("WhatsApp", "3 nouveaux messages") is False
    assert detect_has_preview("Teams", "") is False


def test_diagnostic_detects_connected_hidden_and_missing(monkeypatch) -> None:
    source = WindowsNotificationSource()

    async def fake_ensure_access(_listener) -> bool:
        return True

    async def fake_fetch_toasts(_listener) -> list[RawNotification]:
        return [
            RawNotification(
                id="1",
                app_name="WhatsApp",
                title="Alice",
                body="Tu es dispo ?",
                has_preview=True,
            ),
            RawNotification(
                id="2",
                app_name="Microsoft Teams",
                title="Teams",
                body="Nouveau message",
                has_preview=False,
            ),
        ]

    monkeypatch.setattr(source, "_get_listener", lambda: object())
    monkeypatch.setattr(source, "_ensure_access", fake_ensure_access)
    monkeypatch.setattr(source, "_fetch_toasts", fake_fetch_toasts)

    diagnostics = asyncio.run(
        source.run_diagnostic(["WhatsApp", "Teams", "Discord"])
    )
    by_name = {d.service_name: d for d in diagnostics}

    assert by_name["WhatsApp"].status == "connected"
    assert by_name["Teams"].status == "hidden_preview"
    assert by_name["Discord"].status == "not_detected"
