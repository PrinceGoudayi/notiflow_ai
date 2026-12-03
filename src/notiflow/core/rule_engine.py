from notiflow.domain.models import (
    PriorityLevel,
    Profile,
    RawNotification,
    TriageDecision,
    VoicePolicy,
)


def compute_should_speak(priority: PriorityLevel, policy: VoicePolicy) -> bool:
    """Applique strictement la politique vocale du profil actif."""
    if policy == "silent":
        return False
    if policy == "urgent_only":
        return priority == "urgent"
    if policy == "important_and_urgent":
        return priority in ("urgent", "important")
    return False


class DeterministicRuleEngine:
    """Moteur Niveau 0 : filtrage rapide sans IA ni réseau."""

    async def evaluate(
        self, notification: RawNotification, profile: Profile
    ) -> TriageDecision | None:
        if not profile.is_active:
            return TriageDecision(
                notification_id=notification.id,
                priority="secondary",
                should_speak=False,
                reason="Aucun profil actif",
                decided_by="rules",
            )

        app_lower = notification.app_name.lower().strip()
        title_lower = notification.title.lower().strip()
        full_text_lower = f"{title_lower} {notification.body.lower()}".strip()

        # 1. Filtrage par périmètre d'applications du profil
        if profile.allowed_apps:
            allowed = {app.lower().strip() for app in profile.allowed_apps}
            if app_lower not in allowed:
                return TriageDecision(
                    notification_id=notification.id,
                    priority="noise",
                    should_speak=False,
                    reason=f"Application hors périmètre ({notification.app_name})",
                    decided_by="rules",
                )

        # 2. Liste noire (expéditeurs ou groupes ignorés dans ce profil)
        for ignored in profile.ignored_senders:
            if ignored.lower().strip() in title_lower:
                return TriageDecision(
                    notification_id=notification.id,
                    priority="noise",
                    should_speak=False,
                    reason=f"Expéditeur ou groupe ignoré ({ignored})",
                    decided_by="rules",
                )

        # 3. Règles apprises suite aux corrections de l'utilisateur
        for rule in profile.learned_rules:
            app_match = not rule.app_name or rule.app_name.lower().strip() == app_lower
            sender_match = (
                not rule.sender_or_channel
                or rule.sender_or_channel.lower().strip() in title_lower
            )
            keyword_match = (
                not rule.keyword or rule.keyword.lower().strip() in full_text_lower
            )
            if app_match and sender_match and keyword_match:
                speak = compute_should_speak(rule.forced_priority, profile.voice_policy)
                spoken = (
                    f"Message {rule.forced_priority} sur {notification.app_name} de {notification.title}"
                    if speak
                    else ""
                )
                return TriageDecision(
                    notification_id=notification.id,
                    priority=rule.forced_priority,
                    should_speak=speak,
                    spoken_text=spoken,
                    reason=f"Règle apprise : {rule.note}",
                    decided_by="rules",
                )

        # 4. Expéditeurs ou groupes VIP (passent même si l'aperçu est masqué)
        for vip in profile.vip_senders:
            if vip.lower().strip() in title_lower:
                speak = compute_should_speak("urgent", profile.voice_policy)
                spoken = (
                    f"Message prioritaire sur {notification.app_name} de {notification.title}"
                    if speak
                    else ""
                )
                return TriageDecision(
                    notification_id=notification.id,
                    priority="urgent",
                    should_speak=speak,
                    spoken_text=spoken,
                    reason=f"Contact VIP ({vip})",
                    decided_by="rules",
                )

        # 5. Si l'application masque l'aperçu du message, inutile d'appeler un LLM
        if not notification.has_preview:
            return TriageDecision(
                notification_id=notification.id,
                priority="secondary",
                should_speak=False,
                reason="Aperçu masqué par l'application source",
                decided_by="rules",
            )

        # 6. Mots-clés critiques définis dans le profil
        for kw in profile.urgent_keywords:
            if kw.lower().strip() and kw.lower().strip() in full_text_lower:
                speak = compute_should_speak("urgent", profile.voice_policy)
                spoken = (
                    f"Alerte sur {notification.app_name} de {notification.title} : {kw}"
                    if speak
                    else ""
                )
                return TriageDecision(
                    notification_id=notification.id,
                    priority="urgent",
                    should_speak=speak,
                    spoken_text=spoken,
                    reason=f"Mot-clé critique ({kw})",
                    decided_by="rules",
                )

        # Cas ambigu : délégué au moteur IA (Niveau 1/2) ou classé secondaire par défaut
        return None

