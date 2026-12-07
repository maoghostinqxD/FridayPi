"""VoskListener: ожидание готовности без реального аудио."""

import pytest

from audio import AudioError, VoskListener


def test_wait_ready_timeout(config) -> None:
    with pytest.raises(AudioError):
        VoskListener(config).wait_ready(timeout=0.01)


def test_wait_ready_success(config) -> None:
    listener = VoskListener(config)
    listener._ready.set()
    listener.wait_ready(timeout=0.1)


def test_wait_ready_raises_worker_error(config) -> None:
    listener = VoskListener(config)
    listener._error = RuntimeError("boom")
    listener._ready.set()
    with pytest.raises(AudioError, match="boom"):
        listener.wait_ready(timeout=1)
