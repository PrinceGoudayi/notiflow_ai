from datetime import datetime, timezone
import re
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


PriorityLevel = Literal["urgent", "important", "secondary", "noise"]
VoicePolicy = Literal["silent", "urgent_only", "important_and_urgent"]
DecisionSource = Literal["rules", "ollama", "gemini"]
DiagnosticStatus = Literal["connected", "hidden_preview", "not_detected"]


class RawNotification(BaseModel):
    """Événement entrant normalisé, conservé uniquement en RAM."""

    id: str = Field(..., min_length=1, max_length=128)
    app_name: str = Field(..., min_length=1, max_length=100)
    title: str = Field(default="", max_length=300)
    body: str = Field(default="", max_length=2000)
    has_preview: bool = Field(default=True)
    received_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def conversation_key(self) -> str:
        """Clé utilisée par le tampon anti-rafale pour regrouper les messages d'un même fil."""
        return f"{self.app_name.lower().strip()}:{self.title.lower().strip()}"


class LearnedRule(BaseModel):
    """Règle abstraite issue d'une correction utilisateur (sans donnée privée brute)."""

    id: str = Field(default_factory=lambda: uuid4().hex[:8])
    app_name: str | None = Field(default=None, max_length=100)
    sender_or_channel: str | None = Field(default=None, max_length=150)
    keyword: str | None = Field(default=None, max_length=80)
    forced_priority: PriorityLevel
    note: str = Field(..., max_length=200)


class Profile(BaseModel):
    """Profil de concentration sauvegardé localement sur disque."""

    id: str = Field(default_factory=lambda: uuid4().hex[:8])
    name: str = Field(..., min_length=1, max_length=50)
    description: str = Field(default="", max_length=200)
    is_active: bool = Field(default=False)

    # Périmètre des sources écoutées dans ce profil (liste vide = toutes les sources)
    allowed_apps: list[str] = Field(default_factory=list)

    # Contexte métier injecté au LLM
    project_context: str = Field(default="", max_length=1000)

    # Règles déterministes rapides (Niveau 0)
    vip_senders: list[str] = Field(default_factory=list)
    ignored_senders: list[str] = Field(default_factory=list)
    urgent_keywords: list[str] = Field(default_factory=list)

    # Comportement vocal et règles corrigées
    voice_policy: VoicePolicy = Field(default="urgent_only")
    learned_rules: list[LearnedRule] = Field(default_factory=list)


class TriageDecision(BaseModel):
    """Résultat du filtrage produit par le moteur de règles ou le LLM."""

    notification_id: str
    priority: PriorityLevel
    should_speak: bool
    spoken_text: str = Field(default="", max_length=180)
    reason: str = Field(..., max_length=250)
    decided_by: DecisionSource

    @field_validator("spoken_text")
    @classmethod
    def sanitize_spoken_text(cls, value: str) -> str:
        """Supprime les balises et caractères de contrôle avant envoi au moteur TTS."""
        cleaned = re.sub(r"[<>`{}\[\]]", "", value)
        cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", cleaned)
        return " ".join(cleaned.split()).strip()


class SourceDiagnostic(BaseModel):
    """Résultat de la vérification d'une source lors de l'onboarding."""

    service_name: str
    status: DiagnosticStatus
    hint: str