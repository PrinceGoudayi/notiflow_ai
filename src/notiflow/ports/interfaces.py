from collections.abc import Awaitable, Callable
from typing import Protocol

from notiflow.domain.models import (
    Profile,
    RawNotification,
    SourceDiagnostic,
    TriageDecision,
)


NotificationCallback = Callable[[RawNotification], Awaitable[None]]


class NotificationSource(Protocol):
    """Contrat pour toute source d'événements (Windows aujourd'hui, extension plus tard)."""

    async def start(self, on_notification: NotificationCallback) -> None:
        """Démarre l'écoute en arrière-plan et transmet chaque événement normalisé."""
        ...

    async def stop(self) -> None:
        """Arrête proprement l'écoute."""
        ...

    async def run_diagnostic(self, expected_services: list[str]) -> list[SourceDiagnostic]:
        """Vérifie quels services remontent réellement des notifications exploitables."""
        ...

    async def list_detected_apps(self) -> list[str]:
        """Retourne les applications connues et celles détectées dans Windows."""
        ...


class DecisionEngine(Protocol):
    """Contrat pour tout moteur capable d'arbitrer une notification selon un profil."""

    async def evaluate(
        self, notification: RawNotification, profile: Profile
    ) -> TriageDecision | None:
        """Retourne une décision, ou None si le moteur ne peut pas trancher seul."""
        ...


class VoiceOutput(Protocol):
    """Contrat pour la sortie audio (voix Windows native, Piper, etc.)."""

    async def speak(self, text: str) -> None:
        """Lit un texte court nettoyé de manière non bloquante."""
        ...


class ProfileRepository(Protocol):
    """Contrat pour la persistance des profils sur disque (seule donnée sauvegardée)."""

    def list_profiles(self) -> list[Profile]:
        ...

    def save_profiles(self, profiles: list[Profile]) -> None:
        ...

