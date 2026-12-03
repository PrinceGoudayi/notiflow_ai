from pathlib import Path

from fastapi.testclient import TestClient

from notiflow.adapters.ai_engine import HybridAIDecisionEngine
from notiflow.adapters.profile_repo import JsonProfileRepository
from notiflow.adapters.windows_listener import WindowsNotificationSource
from notiflow.adapters.windows_voice import WindowsNativeVoiceOutput
from notiflow.core.memory_store import InMemoryNotificationStore
from notiflow.core.pipeline import NotiflowPipeline
from notiflow.core.rule_engine import DeterministicRuleEngine
from notiflow.ui.server import create_app


def test_api_blocks_unauthenticated_requests(tmp_path: Path) -> None:
    repo = JsonProfileRepository(file_path=tmp_path / "profiles.json")
    store = InMemoryNotificationStore()
    ai = HybridAIDecisionEngine(mode="disabled")
    voice = WindowsNativeVoiceOutput(enabled=False)
    pipeline = NotiflowPipeline(store, DeterministicRuleEngine(), repo, ai, voice)

    app, token = create_app(
        pipeline=pipeline,
        profile_repo=repo,
        source=WindowsNotificationSource(),
        ai_engine=ai,
        voice_output=voice,
        session_token="secret-test-token",
    )
    client = TestClient(app)

    # Sans jeton : bloqué (protection contre sites web malveillants)
    assert client.get("/api/state").status_code == 401

    # Avec le bon jeton : autorisé
    ok_res = client.get("/api/state", headers={"X-Notiflow-Token": token})
    assert ok_res.status_code == 200
    assert len(ok_res.json()["profiles"]) == 4

    # Envoi d'une notification de test
    test_res = client.post(
        "/api/notifications/test",
        headers={"X-Notiflow-Token": token},
        json={},
    )
    assert test_res.status_code == 200
    assert test_res.json()["status"] == "queued"
