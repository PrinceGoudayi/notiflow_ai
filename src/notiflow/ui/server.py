import asyncio
from collections.abc import Callable
from pathlib import Path
import secrets
from typing import Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from notiflow.adapters.ai_engine import (
    AIMode,
    HybridAIDecisionEngine,
    delete_gemini_api_key,
    load_gemini_api_key,
    save_gemini_api_key,
)
from notiflow.adapters.windows_voice import WindowsNativeVoiceOutput
from notiflow.core.pipeline import NotiflowPipeline
from notiflow.domain.models import PriorityLevel, Profile, RawNotification
from notiflow.ports.interfaces import NotificationSource, ProfileRepository


class CorrectionRequest(BaseModel):
    priority: PriorityLevel
    scope: Literal["sender", "app", "keyword"] = "sender"
    keyword: str | None = None


class DiagnosticRequest(BaseModel):
    services: list[str] = Field(
        default_factory=lambda: ["WhatsApp", "Microsoft Teams", "Discord", "Gmail"]
    )


class SettingsRequest(BaseModel):
    ai_mode: AIMode
    ollama_model: str = Field(default="qwen2.5:3b", min_length=1, max_length=80)
    voice_enabled: bool = True
    gemini_api_key: str | None = None
    clear_gemini_key: bool = False


class TestNotificationRequest(BaseModel):
    app_name: str = Field(default="TestApp", min_length=1, max_length=100)
    title: str = Field(default="Notification de test", max_length=300)
    body: str = Field(
        default="Ceci est un message test urgent pour vérifier Notiflow.",
        max_length=2000,
    )


def create_app(
    pipeline: NotiflowPipeline,
    profile_repo: ProfileRepository,
    source: NotificationSource,
    ai_engine: HybridAIDecisionEngine,
    voice_output: WindowsNativeVoiceOutput,
    session_token: str | None = None,
    listener_error: str | None = None,
    on_shutdown: Callable[[], None] | None = None,
) -> tuple[FastAPI, str]:
    """Construit l'application FastAPI locale protégée par jeton de session."""
    token = session_token or secrets.token_urlsafe(32)
    app = FastAPI(title="Notiflow Local UI", docs_url=None, redoc_url=None)
    html_path = Path(__file__).with_name("index.html")

    def verify_token(x_notiflow_token: str = Header(default="")) -> None:
        if not secrets.compare_digest(x_notiflow_token, token):
            raise HTTPException(status_code=401, detail="Jeton de session invalide")

    @app.get("/", response_class=HTMLResponse)
    def serve_ui() -> str:
        return html_path.read_text(encoding="utf-8")

    @app.get("/api/apps", dependencies=[Depends(verify_token)])
    async def get_available_apps() -> dict[str, list[str]]:
        apps = await source.list_detected_apps()
        return {"apps": apps}

    @app.get("/api/state", dependencies=[Depends(verify_token)])
    def get_state() -> dict:
        profiles = [p.model_dump() for p in profile_repo.list_profiles()]
        notifications = [
            {
                "notification": item.notification.model_dump(mode="json"),
                "decision": item.decision.model_dump(mode="json"),
            }
            for item in pipeline.store.list_all()
        ]
        return {
            "profiles": profiles,
            "notifications": notifications,
            "settings": {
                "ai_mode": ai_engine.mode,
                "ollama_model": ai_engine.ollama_model,
                "voice_enabled": voice_output.enabled,
                "has_gemini_key": bool(load_gemini_api_key()),
            },
            "listener_error": listener_error,
        }

    @app.post("/api/profiles", dependencies=[Depends(verify_token)])
    def upsert_profile(profile: Profile) -> list[dict]:
        profiles = profile_repo.list_profiles()
        if profile.is_active:
            for existing in profiles:
                existing.is_active = False

        updated = False
        for idx, existing in enumerate(profiles):
            if existing.id == profile.id:
                profiles[idx] = profile
                updated = True
                break
        if not updated:
            profiles.append(profile)

        profile_repo.save_profiles(profiles)
        return [p.model_dump() for p in profiles]

    @app.post("/api/profiles/{profile_id}/toggle", dependencies=[Depends(verify_token)])
    def toggle_profile(profile_id: str) -> list[dict]:
        """Active ce profil (en désactivant les autres) ou le désactive s'il était actif."""
        profiles = profile_repo.list_profiles()
        target = next((p for p in profiles if p.id == profile_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail="Profil introuvable")

        new_state = not target.is_active
        for profile in profiles:
            profile.is_active = (profile.id == profile_id) and new_state

        profile_repo.save_profiles(profiles)
        return [p.model_dump() for p in profiles]

    @app.delete("/api/profiles/{profile_id}", dependencies=[Depends(verify_token)])
    def delete_profile(profile_id: str) -> list[dict]:
        profiles = profile_repo.list_profiles()
        if len(profiles) <= 1:
            raise HTTPException(
                status_code=400, detail="Au moins un profil doit être conservé."
            )
        remaining = [p for p in profiles if p.id != profile_id]
        profile_repo.save_profiles(remaining)
        return [p.model_dump() for p in remaining]

    @app.delete(
        "/api/profiles/{profile_id}/rules/{rule_id}",
        dependencies=[Depends(verify_token)],
    )
    def delete_learned_rule(profile_id: str, rule_id: str) -> list[dict]:
        profiles = profile_repo.list_profiles()
        for profile in profiles:
            if profile.id == profile_id:
                profile.learned_rules = [
                    r for r in profile.learned_rules if r.id != rule_id
                ]
        profile_repo.save_profiles(profiles)
        return [p.model_dump() for p in profiles]

    @app.post(
        "/api/notifications/{notification_id}/correct",
        dependencies=[Depends(verify_token)],
    )
    def correct_notification(notification_id: str, req: CorrectionRequest) -> dict:
        rule = pipeline.correct_decision(
            notification_id=notification_id,
            new_priority=req.priority,
            scope=req.scope,
            keyword=req.keyword,
        )
        if rule is None:
            raise HTTPException(status_code=404, detail="Notification introuvable en RAM")
        return {"status": "ok", "rule": rule.model_dump()}

    @app.post("/api/notifications/purge", dependencies=[Depends(verify_token)])
    def purge_ram() -> dict:
        pipeline.store.purge()
        return {"status": "purged"}

    @app.post("/api/notifications/test", dependencies=[Depends(verify_token)])
    async def send_test_notification(req: TestNotificationRequest) -> dict:
        notif = RawNotification(
            id=f"test-{uuid4().hex[:8]}",
            app_name=req.app_name,
            title=req.title,
            body=req.body,
            has_preview=True,
        )
        await pipeline.ingest(notif)
        return {"status": "queued", "id": notif.id}

    @app.post("/api/diagnostic", dependencies=[Depends(verify_token)])
    async def run_diagnostic(req: DiagnosticRequest) -> list[dict]:
        results = await source.run_diagnostic(req.services)
        return [item.model_dump() for item in results]

    @app.post("/api/settings", dependencies=[Depends(verify_token)])
    def update_settings(req: SettingsRequest) -> dict:
        ai_engine.mode = req.ai_mode
        ai_engine.ollama_model = req.ollama_model.strip()
        voice_output.enabled = req.voice_enabled

        if req.clear_gemini_key:
            delete_gemini_api_key()
        elif req.gemini_api_key and req.gemini_api_key.strip():
            save_gemini_api_key(req.gemini_api_key)

        return {
            "ai_mode": ai_engine.mode,
            "ollama_model": ai_engine.ollama_model,
            "voice_enabled": voice_output.enabled,
            "has_gemini_key": bool(load_gemini_api_key()),
        }

    @app.post("/api/shutdown", dependencies=[Depends(verify_token)])
    async def shutdown_app() -> dict:
        if on_shutdown is not None:
            loop = asyncio.get_running_loop()
            loop.call_later(0.2, on_shutdown)
        return {"status": "shutting_down"}

    return app, token
