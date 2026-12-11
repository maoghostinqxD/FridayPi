"""Friday Remote TTS: живой русский голос Windows (Ирина) по HTTP.

Запускать на ПК: python remote_tts_server.py
Pi шлёт POST /speak с {"text": "..."} и получает WAV (audio/wav).

Только стандартная библиотека + System.Speech через PowerShell — без pip.
"""

from __future__ import annotations

import base64
import http.server
import json
import logging
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

LOG = logging.getLogger("friday-tts")

HOST = "0.0.0.0"
PORT = 11435
VOICE = "Microsoft Irina Desktop"
RATE = 1

_PS = shutil.which("powershell") or shutil.which("pwsh")


def synthesize(text: str, path: Path) -> bool:
    """Сохраняет речь Ирины в WAV через PowerShell SAPI."""
    if not _PS:
        return False
    script = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        f"$names = @($s.GetInstalledVoices() | ForEach-Object {{ $_.VoiceInfo.Name }}); "
        f"if ($names -contains '{VOICE}') {{ $s.SelectVoice('{VOICE}') }}; "
        f"$s.Rate = {RATE}; "
        "$t = [Text.Encoding]::UTF8.GetString("
        "[Convert]::FromBase64String($env:FRIDAY_TTS_TEXT)); "
        f"$s.SetOutputToWaveFile('{path.as_posix()}'); "
        "$s.Speak($t); $s.Dispose()"
    )
    import os

    env = os.environ.copy()
    env["FRIDAY_TTS_TEXT"] = base64.b64encode(text.encode("utf-8")).decode("ascii")
    try:
        result = subprocess.run(
            [_PS, "-NoProfile", "-NonInteractive", "-Command", script],
            env=env,
            capture_output=True,
            timeout=60,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        LOG.warning("SAPI: %s", exc)
        return False
    return result.returncode == 0 and path.is_file() and path.stat().st_size > 44


class Handler(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        if self.path != "/speak":
            self.send_error(404)
            return
        length = int(self.headers.get("Content-Length", 0))
        payload = json.loads(self.rfile.read(length).decode("utf-8"))
        text = str(payload.get("text", "")).strip()
        if not text or len(text) > 2000:
            self.send_error(400)
            return
        with tempfile.TemporaryDirectory() as folder:
            wav = Path(folder) / "answer.wav"
            if not synthesize(text, wav):
                self.send_error(500)
                return
            data = wav.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            body = json.dumps(
                {"ok": True, "voice": VOICE, "sapi": bool(_PS)}
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)

    def log_message(self, fmt, *args):
        LOG.info(fmt, *args)


def main() -> None:
    logging.basicConfig(level=logging.INFO)
    server = http.server.ThreadingHTTPServer((HOST, PORT), Handler)
    LOG.info("Friday TTS на http://%s:%d, голос %s", HOST, PORT, VOICE)
    server.serve_forever()


if __name__ == "__main__":
    main()
