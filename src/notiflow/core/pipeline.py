from typing import Literal

from notiflow.core.debouncer import ConversationDebouncer
from notiflow.core.memory_store import InMemoryNotificationStore
from notiflow.core.rule_engine import DeterministicRuleEngine
from notiflow.domain.models import (
    LearnedRule,
    PriorityLevel,
    Profile,
    RawNotification,
    TriageDecision,
)
from notiflow.ports.interfaces import (
    DecisionEngine,
    ProfileRepository,
    VoiceOutput,
)


class NotiflowPipeline:
    """Orchestrateur central reliant ingestion, debouncing, règles, IA et voix."""

    def __init__(
        self,
        store: InMemoryNotificationStore,
        rule_engine: DeterministicRuleEngine,
        profile_repo: ProfileRepository,
        ai_engine: DecisionEngine | None = None,
        voice_output: VoiceOutput | None = None,
        debounce_seconds: float = 2.0,
    ) -> None:
        self.store = store
        self.rule_engine = rule_engine
        self.profile_repo = profile_repo
        self.ai_engine = ai_engine
        self.voice_output = voice_output
        self.debouncer = ConversationDebouncer(
            on_flush=self._process_merged,
            delay_seconds=debounce_seconds,
        )

    def get_active_profile(self) -> Profile | None:
        """Retourne le profil actuellement actif sur disque."""
        for profile in self.profile_repo.list_profiles():
            if profile.is_active:
                return profile
        return None

    async def ingest(self, notification: RawNotification) -> None:
        """Point d'entrée unique pour toute notification captée par une source."""
        if self.store.is_duplicate(notification.id):
            return
        self.store.mark_seen(notification.id)
        await self.debouncer.push(notification)

    async def _process_merged(self, notification: RawNotification) -> None:
        """Traite une notification après regroupement anti-rafale."""
        profile = self.get_active_profile()
        if profile is None:
            decision = TriageDecision(
                notification_id=notification.id,
                priority="secondary",
                should_speak=False,
                reason="Aucun profil actif",
                decided_by="rules",
            )
            self.store.save(notification, decision)
            return

        # Étape 1 : Moteur déterministe Niveau 0 (0 ms)
        decision = await self.rule_engine.evaluate(notification, profile)

        # Étape 2 : Escalade vers l'IA locale uniquement si le Niveau 0 n'a pas tranché
        if decision is None and self.ai_engine is not None:
            try:
                decision = await self.ai_engine.evaluate(notification, profile)
            except Exception:
                decision = None

        # Étape 3 : Repli silencieux sécurisé si l'IA est absente ou en erreur
        if decision is None:
            decision = TriageDecision(
                notification_id=notification.id,
                priority="secondary",
                should_speak=False,
                reason="Classé secondaire par défaut (IA indisponible ou non configurée)",
                decided_by="rules",
            )

        self.store.save(notification, decision)

        # Étape 4 : Annonce vocale uniquement si autorisée par la décision
        if decision.should_speak and decision.spoken_text and self.voice_output is not None:
            try:
                await self.voice_output.speak(decision.spoken_text)
            except Exception:
                pass

    def correct_decision(
        self,
        notification_id: str,
        new_priority: PriorityLevel,
        scope: Literal["sender", "app", "keyword"] = "sender",
        keyword: str | None = None,
    ) -> LearnedRule | None:
        """Applique une correction utilisateur sans jamais sauvegarder le contenu privé."""
        stored = self.store.get(notification_id)
        if stored is None:
            return None

        # Mise à jour immédiate en RAM
        updated_decision = stored.decision.model_copy(
            update={
                "priority": new_priority,
                "should_speak": False,
                "reason": "Corrigé manuellement par l'utilisateur",
            }
        )
        self.store.save(stored.notification, updated_decision)

        profiles = self.profile_repo.list_profiles()
        active_profile = next((p for p in profiles if p.is_active), None)
        if active_profile is None:
            return None

        sender = stored.notification.title.strip() if scope == "sender" else None
        clean_kw = keyword.strip() if (scope == "keyword" and keyword) else None

        rule = LearnedRule(
            app_name=stored.notification.app_name,
            sender_or_channel=sender,
            keyword=clean_kw,
            forced_priority=new_priority,
            note=f"Correction utilisateur ({scope} -> {new_priority})",
        )
        active_profile.learned_rules.append(rule)
        self.profile_repo.save_profiles(profiles)
        return rule

    async def shutdown(self) -> None:
        """Arrête les tâches en cours et purge toutes les données sensibles en RAM."""
        await self.debouncer.stop()
        self.store.purge()
