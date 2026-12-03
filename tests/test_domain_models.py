from notiflow.domain.models import Profile, RawNotification, TriageDecision


def test_spoken_text_sanitization() -> None:
    decision = TriageDecision(
        notification_id="notif-1",
        priority="urgent",
        should_speak=True,
        spoken_text="<speak>Urgence sur WhatsApp\n\x00 : serveur bloqué</speak>",
        reason="Mot-clé critique détecté",
        decided_by="rules",
    )
    assert "<" not in decision.spoken_text
    assert ">" not in decision.spoken_text
    assert decision.spoken_text == "speakUrgence sur WhatsApp : serveur bloqué/speak"


def test_conversation_key_normalization() -> None:
    notif = RawNotification(
        id="42",
        app_name=" WhatsApp ",
        title=" Équipe Projet ",
        body="Tu es dispo ?",
    )
    assert notif.conversation_key == "whatsapp:équipe projet"


def test_profile_defaults() -> None:
    profile = Profile(name="Travail", project_context="Refonte API backend")
    assert profile.voice_policy == "urgent_only"
    assert profile.is_active is False