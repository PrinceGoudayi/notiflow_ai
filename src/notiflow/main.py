import asyncio
from pathlib import Path
import shutil
import socket
import subprocess
import tempfile
import webbrowser

import uvicorn

from notiflow.adapters.ai_engine import HybridAIDecisionEngine
from notiflow.adapters.profile_repo import JsonProfileRepository
from notiflow.adapters.windows_listener import WindowsNotificationSource
from notiflow.adapters.windows_voice import WindowsNativeVoiceOutput
from notiflow.core.memory_store import InMemoryNotificationStore
from notiflow.core.pipeline import NotiflowPipeline
from notiflow.core.rule_engine import DeterministicRuleEngine
from notiflow.ui.server import create_app


def _find_free_local_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _find_webview_browser() -> str | None:
    """Locate Edge or Chrome on Windows to launch a chromeless desktop window."""
    candidates = [
        shutil.which("msedge"),
        shutil.which("chrome"),
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def _launch_desktop_window(url: str) -> tuple[subprocess.Popen[bytes] | None, Path | None]:
    """Open Notiflow as a standalone app window without browser tabs or URL bar."""
    browser = _find_webview_browser()
    if not browser:
        webbrowser.open(url)
        return None, None

    temp_profile = Path(tempfile.mkdtemp(prefix="notiflow_ui_"))
    proc = subprocess.Popen(
        [
            browser,
            f"--app={url}",
            f"--user-data-dir={temp_profile}",
            "--window-size=920,720",
            "--no-first-run",
            "--no-default-browser-check",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return proc, temp_profile


async def run_notiflow() -> None:
    profile_repo = JsonProfileRepository()
    store = InMemoryNotificationStore()
    rule_engine = DeterministicRuleEngine()
    ai_engine = HybridAIDecisionEngine(mode="auto")
    voice_output = WindowsNativeVoiceOutput(enabled=True)

    pipeline = NotiflowPipeline(
        store=store,
        rule_engine=rule_engine,
        profile_repo=profile_repo,
        ai_engine=ai_engine,
        voice_output=voice_output,
    )
    source = WindowsNotificationSource(poll_interval_seconds=1.0)

    listener_error: str | None = None
    try:
        await source.start(pipeline.ingest)
    except Exception as exc:
        listener_error = f"Écouteur Windows inactif : {exc}"

    port = _find_free_local_port()
    server_ref: uvicorn.Server | None = None

    def trigger_shutdown() -> None:
        if server_ref is not None:
            server_ref.should_exit = True

    app, token = create_app(
        pipeline=pipeline,
        profile_repo=profile_repo,
        source=source,
        ai_engine=ai_engine,
        voice_output=voice_output,
        listener_error=listener_error,
        on_shutdown=trigger_shutdown,
    )

    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server_ref = uvicorn.Server(config)

    url = f"http://127.0.0.1:{port}/#token={token}"
    window_proc, temp_profile = _launch_desktop_window(url)

    async def _watch_window_close() -> None:
        if window_proc is not None:
            await asyncio.to_thread(window_proc.wait)
            trigger_shutdown()

    watcher_task = asyncio.create_task(_watch_window_close())

    try:
        await server_ref.serve()
    finally:
        watcher_task.cancel()
        if window_proc is not None and window_proc.poll() is None:
            window_proc.terminate()
        if temp_profile is not None:
            shutil.rmtree(temp_profile, ignore_errors=True)
        await source.stop()
        await pipeline.shutdown()
        print("Notiflow arrêté : données en RAM purgées.")


def main() -> None:
    try:
        asyncio.run(run_notiflow())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
