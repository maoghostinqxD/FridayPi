"""Плеер mpv с подставными процессом и IPC."""

import dataclasses

from music import MusicPlayer


class FakeProcess:
    def __init__(self) -> None:
        self.terminated = False

    def poll(self):
        return None

    def terminate(self):
        self.terminated = True


def make_player(config):
    spawned = []
    sent = []

    def spawn(command, **kwargs):
        process = FakeProcess()
        spawned.append((command, process))
        return process

    def send(pipe, payload):
        sent.append(payload)
        return True

    return MusicPlayer(config, spawn=spawn, ipc_send=send), spawned, sent


def test_play_music_without_files(config) -> None:
    player, spawned, sent = make_player(config)
    assert "Нет музыки" in player.play_music()
    assert spawned == []


def test_play_music(config, monkeypatch) -> None:
    monkeypatch.setattr("music.shutil.which", lambda name: "/usr/bin/mpv")
    config.music_dir.mkdir(parents=True)
    (config.music_dir / "a.mp3").touch()
    (config.music_dir / "b.txt").touch()
    player, spawned, sent = make_player(config)

    assert player.play_music() == "Включаю музыку."
    command, process = spawned[-1]
    assert "--shuffle" in command
    assert str(config.music_dir / "a.mp3") in command
    assert str(config.music_dir / "b.txt") not in command


def test_play_radio(config, monkeypatch) -> None:
    monkeypatch.setattr("music.shutil.which", lambda name: "/usr/bin/mpv")
    config = dataclasses.replace(config, radio_url="http://stream")
    player, spawned, sent = make_player(config)
    assert player.play_radio() == "Включаю радио."
    assert "http://stream" in spawned[-1][0]


def test_play_radio_not_configured(config) -> None:
    player, spawned, sent = make_player(config)
    assert "Радио не настроено" in player.play_radio()
    assert spawned == []


def test_pause_and_next(config) -> None:
    player, spawned, sent = make_player(config)
    player._process = FakeProcess()
    assert player.pause() == "Пауза."
    assert player.next() == "Следующий трек."
    assert sent == [
        ["set_property", "pause", True],
        ["playlist-next"],
    ]


def test_stop(config) -> None:
    player, spawned, sent = make_player(config)
    assert player.stop() == "Музыка и так не играет."
    process = FakeProcess()
    player._process = process
    assert player.stop() == "Выключаю музыку."
    assert process.terminated


def test_search_urls() -> None:
    from music import soundcloud_search_url, youtube_search_url

    youtube = youtube_search_url("я в зоопарке")
    assert youtube.startswith("https://www.youtube.com/results?search_query=")
    assert "soundcloud.com/search?q=" in soundcloud_search_url("black")


def test_resolve_video_uses_ytdlp(config, monkeypatch) -> None:
    monkeypatch.setattr("music.shutil.which", lambda name: "/usr/bin/yt-dlp")
    calls = {}

    class Result:
        returncode = 0
        stdout = "https://youtu.be/abc\n"

    def fake_run(command, **kwargs):
        calls["command"] = command
        return Result()

    monkeypatch.setattr("music.subprocess.run", fake_run)
    player, spawned, sent = make_player(config)
    assert player.resolve_video("котики") == "https://youtu.be/abc"
    assert "ytsearch1:котики" in calls["command"]


def test_resolve_song_without_ytdlp(config, monkeypatch) -> None:
    monkeypatch.setattr("music.shutil.which", lambda name: None)
    player, spawned, sent = make_player(config)
    assert player.resolve_song("песня") is None
