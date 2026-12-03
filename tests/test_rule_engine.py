import asyncio

from notiflow.core.rule_engine import DeterministicRuleEngine
from notiflow.domain.models import Profile, RawNotification


def _work_profile() -> Profile:
    return Profile(
        name="Travail",
        is_active=True,
        allowed_apps=["WhatsApp", "Microsoft Teams"],
        vip_senders=["Lead Tech"],
        ignored_senders=["Groupe Détente"],
        urgent_keywords=["prod", "bloqué"],
        voice_policy="urgent_only",
    )


def test_ignored_app_is_filtered_out() -> None:
    engine = DeterministicRuleEngine()
    notif = RawNotification(id="1", app_name="Discord", title="Général", body="Salut")
    decision = asyncio.run(engine.evaluate(notif, _work_profile()))

    assert decision is not None
    assert decision.priority == "noise"
    assert decision.should_speak is False


def test_vip_sender_triggers_voice_even_without_preview() -> None:
    engine = DeterministicRuleEngine()
    notif = RawNotification(
        id="2",
        app_name="WhatsApp",
        title="Lead Tech",
        body="Nouveau message",
        has_preview=False,
    )
    decision = asyncio.run(engine.evaluate(notif, _work_profile()))

    assert decision is not None
    assert decision.priority == "urgent"
    assert decision.should_speak is True
    assert "Lead Tech" in decision.spoken_text


def test_hidden_preview_non_vip_does_not_escalate_to_llm() -> None:
    engine = DeterministicRuleEngine()
    notif = RawNotification(
        id="3",
        app_name="WhatsApp",
        title="Collègue",
        body="Nouveau message",
        has_preview=False,
    )
    decision = asyncio.run(engine.evaluate(notif, _work_profile()))

    assert decision is not None
    assert decision.priority == "secondary"
    assert decision.should_speak is False


def test_ambiguous_message_returns_none_for_ai_fallback() -> None:
    engine = DeterministicRuleEngine()
    notif = RawNotification(
        id="4",
        app_name="Microsoft Teams",
        title="Paul",
        body="Tu as deux minutes pour regarder le ticket ?",
        has_preview=True,
    )
    decision = asyncio.run(engine.evaluate(notif, _work_profile()))

    assert decision is None

