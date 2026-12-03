import asyncio

from notiflow.adapters.ai_engine import HybridAIDecisionEngine, _LLMRawOutput
from notiflow.domain.models import Profile, RawNotification


def test_ai_engine_respects_silent_profile_policy(monkeypatch) -> None:
    engine = HybridAIDecisionEngine(mode="ollama")

    async def fake_ollama(_sys: str, _usr: str) -> _LLMRawOutput:
        return _LLMRawOutput(
            priority="urgent",
            spoken_summary="Serveur bloqué",
            reason="Incident critique",
        )

    monkeypatch.setattr(engine, "_call_ollama", fake_ollama)

    notif = RawNotification(
        id="501",
        app_name="WhatsApp",
        title="Ops",
        body="La base de données ne répond plus",
    )
    silent_profile = Profile(name="Repos", is_active=True, voice_policy="silent")

    decision = asyncio.run(engine.evaluate(notif, silent_profile))
    assert decision is not None
    assert decision.priority == "urgent"
    assert decision.should_speak is False
    assert decision.spoken_text == ""


def test_ai_engine_returns_none_when_disabled() -> None:
    engine = HybridAIDecisionEngine(mode="disabled")
    notif = RawNotification(id="502", app_name="Teams", title="Paul", body="Test")
    profile = Profile(name="Travail", is_active=True)

    assert asyncio.run(engine.evaluate(notif, profile)) is None
