import asyncio
import os
import subprocess
import sys


_PS_SPEAK_SCRIPT = (
    "Add-Type -AssemblyName System.Speech; "
    "$synth = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
    "$synth.Rate = 1; "
    "$synth.Speak($env:NOTIFLOW_SPEECH_TEXT)"
)


class WindowsNativeVoiceOutput:
    """Synthèse vocale locale sans dépendance externe via Windows System.Speech."""

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self._lock = asyncio.Lock()

    async def speak(self, text: str) -> None:
        clean_text = " ".join(text.split()).strip()
        if not self.enabled or not clean_text or sys.platform != "win32":
            return

        async with self._lock:
            env = {**os.environ, "NOTIFLOW_SPEECH_TEXT": clean_text}
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            proc = await asyncio.create_subprocess_exec(
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-Command",
                _PS_SPEAK_SCRIPT,
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=creation_flags,
            )
            await proc.wait()
