import asyncio

from notiflow.core.debouncer import ConversationDebouncer
from notiflow.core.memory_store import InMemoryNotificationStore
from notiflow.domain.models import RawNotification, TriageDecision


def test_memory_store_bounds_and_purge() -> None:
    store = InMemoryNotificationStore(max_items=2, max_seen_ids=3)

    for idx in range(3):
        notif = RawNotification(id=str(idx), app_name="WhatsApp", title="Alice", body=f"Msg {idx}")
        decision = TriageDecision(
            notification_id=str(idx),
            priority="secondary",
            should_speak=False,
            reason="Test",
            decided_by="rules",
        )
        store.save(notif, decision)

    assert store.get("0") is None
    assert store.get("1") is not None
    assert store.get("2") is not None
    assert store.is_duplicate("2") is True

    store.purge()
    assert store.list_all() == []
    assert store.is_duplicate("2") is False


def test_debouncer_merges_rapid_bursts() -> None:
    async def run() -> list[RawNotification]:
        flushed: list[RawNotification] = []

        async def handle_flushed(notif: RawNotification) -> None:
            flushed.append(notif)

        debouncer = ConversationDebouncer(on_flush=handle_flushed, delay_seconds=0.05)

        await debouncer.push(RawNotification(id="1", app_name="WhatsApp", title="Bob", body="Salut"))
        await asyncio.sleep(0.02)
        await debouncer.push(RawNotification(id="2", app_name="WhatsApp", title="Bob", body="Le serveur"))
        await asyncio.sleep(0.02)
        await debouncer.push(RawNotification(id="3", app_name="WhatsApp", title="Bob", body="est bloqué"))

        await asyncio.sleep(0.1)
        await debouncer.stop()
        return flushed

    results = asyncio.run(run())
    assert len(results) == 1
    assert results[0].id == "3"
    assert results[0].body == "Salut\nLe serveur\nest bloqué"
