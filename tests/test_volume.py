"""Громкость через amixer (с подставным runner)."""

from volume import VolumeController


class Result:
    def __init__(self, stdout: str = "", returncode: int = 0) -> None:
        self.stdout = stdout
        self.returncode = returncode


def test_get(config) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return Result("Front Left: Playback 42 [42%] [on]")

    assert VolumeController(config, runner=runner).get() == 42
    assert calls[0][:2] == ["amixer", "sget"]


def test_set_and_mute(config) -> None:
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return Result()

    volume = VolumeController(config, runner=runner)
    assert volume.set(150) is True
    assert calls[-1][-1] == "100%"
    assert volume.mute() is True
    assert calls[-1][-1] == "mute"
    assert volume.mute(False) is True
    assert calls[-1][-1] == "unmute"


def test_missing_amixer(config) -> None:
    def runner(command, **kwargs):
        raise FileNotFoundError("amixer")

    volume = VolumeController(config, runner=runner)
    assert volume.get() is None
    assert volume.set(50) is False
