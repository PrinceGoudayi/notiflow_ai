import asyncio

from notiflow.core.memory_store import InMemoryNotificationStore
from notiflow.core.pipeline import NotiflowPipeline
from notiflow.core.rule_engine import DeterministicRuleEngine
from notiflow.domain.models import Profile, RawNotification, TriageDecision


class FakeProfileRepo:
    def __init__(self, profiles: list[Profile]) -> None:
        self._profiles = profiles

    def list_profiles(self) -> list[Profile]:
        return self._profiles

    def save_profiles(self, profiles: list[Profile]) -> None:
        self._profiles = profiles


class FakeAIEngine:
    def __init__(self, should_fail: bool = False) -> None:
        self.should_fail = should_fail
        self.calls = 0

    async def evaluate(
        self, notification: RawNotification, profile: Profile
    ) -> TriageDecision | None:
        self.calls += 1
        if self.should_fail:
            raise RuntimeError("Ollama timeout")
        return TriageDecision(
            notification_id=notification.id,
            priority="urgent",
            should_speak=True,
            spoken_text=f"Alerte IA de {notification.title}",
            reason="Contexte critique détecté par l'IA",
            decided_by="ollama",
        )


class FakeVoiceOutput:
    def __init__(self) -> None:
        self.spoken: list[str] = []

    async def speak(self, text: str) -> None:
        self.spoken.append(text)


def test_pipeline_ai_escalation_voice_and_correction() -> None:
    async def run() -> None:
        profile = Profile(name="Travail", is_active=True, allowed_apps=["WhatsApp"])
        repo = FakeProfileRepo([profile])
        store = InMemoryNotificationStore()
        ai = FakeAIEngine()
        voice = FakeVoiceOutput()

        pipeline = NotiflowPipeline(
            store=store,
            rule_engine=DeterministicRuleEngine(),
            profile_repo=repo,
            ai_engine=ai,
            voice_output=voice,
            debounce_seconds=0.03,
        )

        notif = RawNotification(
            id="100",
            app_name="WhatsApp",
            title="Client A",
            body="Le déploiement échoue avec une erreur 500",
        )
        await pipeline.ingest(notif)
        # Doublon immédiat ignoré
        await pipeline.ingest(notif)

        await asyncio.sleep(0.08)

        assert ai.calls == 1
        assert voice.spoken == ["Alerte IA de Client A"]
        stored = store.get("100")
        assert stored is not None
        assert stored.decision.priority == "urgent"

        # Correction utilisateur : rétrograder Client A en bruit sans fuite du body
        rule = pipeline.correct_decision("100", new_priority="noise", scope="sender")
        assert rule is not None
        assert rule.sender_or_channel == "Client A"
        assert "500" not in rule.model_dump_json()

        await pipeline.shutdown()
        assert store.list_all() == []

    asyncio.run(run())


def test_pipeline_survives_ai_failure() -> None:
    async def run() -> None:
        profile = Profile(name="Travail", is_active=True)
        repo = FakeProfileRepo([profile])
        store = InMemoryNotificationStore()
        failing_ai = FakeAIEngine(should_fail=True)

        pipeline = NotiflowPipeline(
            store=store,
            rule_engine=DeterministicRuleEngine(),
            profile_repo=repo,
            ai_engine=failing_ai,
            debounce_seconds=0.02,
        )

        await pipeline.ingest(
            RawNotification(id="200", app_name="Teams", title="Bob", body="Point rapide ?")
        )
        await asyncio.sleep(0.06)

        stored = store.get("200")
        assert stored is not None
        assert stored.decision.priority == "secondary"
        assert stored.decision.should_speak is False
        await pipeline.shutdown()

    asyncio.run(run())
