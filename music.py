"""Плеер mpv для колонки: музыка из папки и интернет-радио."""

from __future__ import annotations

import json
import logging
import shutil
import socket
import subprocess
import sys
import urllib.parse
from pathlib import Path

from config import Config

logger = logging.getLogger(__name__)

AUDIO_EXTENSIONS = {".mp3", ".flac", ".ogg", ".wav", ".m4a", ".opus", ".aac"}


def youtube_search_url(query: str) -> str:
    return (
        "https://www.youtube.com/results?search_query="
        + urllib.parse.quote_plus(query)
    )


def soundcloud_search_url(query: str) -> str:
    return "https://soundcloud.com/search?q=" + urllib.parse.quote_plus(query)


def with_autoplay(url: str) -> str:
    return url + ("&" if "?" in url else "?") + "autoplay=1"


class MusicPlayer:
    """Запускает mpv и управляет им через IPC (пауза, следующий трек, стоп)."""

    def __init__(
        self,
        config: Config,
        spawn=subprocess.Popen,
        ipc_send=None,
    ) -> None:
        self.config = config
        self.spawn = spawn
        self._ipc_send = ipc_send or self._send_ipc
        self._process = None
        self._pipe = (
            r"\\.\pipe\friday-mpv"
            if sys.platform.startswith("win")
            else "/tmp/friday-mpv.sock"
        )

    @property
    def playing(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def play_music(self) -> str:
        files = self._music_files()
        if not files:
            return f"Нет музыки. Положите файлы в {self.config.music_dir}."
        if not self._start(files, shuffle=True):
            return "mpv не установлен."
        return "Включаю музыку."

    def play_radio(self) -> str:
        url = self.config.radio_url.strip()
        if not url:
            return "Радио не настроено: укажите FRIDAY_RADIO_URL в .env."
        if not self._start([url]):
            return "mpv не установлен."
        return "Включаю радио."

    def resolve_video(self, query: str) -> str | None:
        """Первый результат YouTube без полной загрузки видео."""
        return self._ytdlp(
            [
                f"ytsearch1:{query}",
                "--flat-playlist",
                "--print",
                "webpage_url",
            ]
        )

    def resolve_song(self, query: str) -> str | None:
        """Прямой аудиопоток первого трека SoundCloud."""
        return self._ytdlp([f"scsearch1:{query}", "-g", "-f", "bestaudio/best"])

    def play_stream(self, url: str) -> bool:
        return self._start([url])

    def _ytdlp(self, arguments: list[str]) -> str | None:
        binary = shutil.which("yt-dlp")
        if binary is None:
            return None
        try:
            result = subprocess.run(
                [
                    binary,
                    *arguments,
                    "--no-warnings",
                    "--quiet",
                    "--socket-timeout",
                    "5",
                ],
                capture_output=True,
                text=True,
                timeout=15,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if result.returncode != 0:
            return None
        lines = (result.stdout or "").strip().splitlines()
        return lines[0].strip() if lines else None

    def pause(self) -> str:
        if self._command(["set_property", "pause", True]):
            return "Пауза."
        return "Музыка не играет."

    def resume(self) -> str:
        if self._command(["set_property", "pause", False]):
            return "Продолжаю."
        return "Музыка не играет."

    def next(self) -> str:
        if self._command(["playlist-next"]):
            return "Следующий трек."
        return "Музыка не играет."

    def stop(self) -> str:
        if self._process is None:
            return "Музыка и так не играет."
        try:
            self._process.terminate()
        except OSError:
            pass
        self._process = None
        return "Выключаю музыку."

    def _music_files(self) -> list[str]:
        folder = Path(self.config.music_dir)
        if not folder.is_dir():
            return []
        return sorted(
            str(path)
            for path in folder.rglob("*")
            if path.suffix.lower() in AUDIO_EXTENSIONS
        )

    def _start(self, targets: list[str], shuffle: bool = False) -> bool:
        binary = shutil.which("mpv")
        if binary is None:
            return False
        self.stop()
        command = [
            binary,
            "--no-video",
            "--really-quiet",
            f"--input-ipc-server={self._pipe}",
        ]
        if shuffle:
            command.append("--shuffle")
        command.extend(targets)
        try:
            self._process = self.spawn(
                command,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError as exc:
            logger.warning("mpv не запустился: %s", exc)
            self._process = None
            return False
        return True

    def _command(self, payload: list[object]) -> bool:
        if not self.playing:
            return False
        try:
            return self._ipc_send(self._pipe, payload)
        except OSError as exc:
            logger.warning("IPC mpv: %s", exc)
            return False

    @staticmethod
    def _send_ipc(pipe: str, payload: list[object]) -> bool:
        data = json.dumps({"command": payload}) + "\n"
        if sys.platform.startswith("win"):
            with open(pipe, "w", encoding="utf-8") as handle:
                handle.write(data)
        else:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.connect(pipe)
                sock.sendall(data.encode("utf-8"))
        return True
