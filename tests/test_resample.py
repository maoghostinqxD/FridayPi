"""Resample аудио без внешних зависимостей."""

import array

from audio import VoskListener


def test_downsample_length() -> None:
    source = array.array("h", [1000] * 48000).tobytes()
    result = VoskListener._downsample(source, 48000, 16000)
    assert len(result) == 16000 * 2


def test_downsample_identity() -> None:
    source = array.array("h", [1, 2, 3, 4]).tobytes()
    assert VoskListener._downsample(source, 16000, 16000) == source


def test_downsample_empty() -> None:
    assert VoskListener._downsample(b"", 48000, 16000) == b""
