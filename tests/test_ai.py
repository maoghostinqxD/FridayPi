"""Клиент Ollama: выключен по умолчанию, корректный запрос, ошибки."""

import dataclasses
import json

import pytest

from ai import AIDisabled, AIError, OllamaAI


def test_disabled_by_default(config) -> None:
    with pytest.raises(AIDisabled):
        OllamaAI(config).ask([{"role": "user", "content": "привет"}])


def test_ask_builds_request(monkeypatch, config) -> None:
    config = dataclasses.replace(
        config,
        ai_enabled=True,
        ollama_url="http://pc:11434",
        ollama_model="test-model",
    )
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"message": {"content": " Привет! "}}).encode("utf-8")

    def fake_urlopen(request, timeout=None):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        captured["timeout"] = timeout
        return FakeResponse()

    monkeypatch.setattr("ai.urllib.request.urlopen", fake_urlopen)

    answer = OllamaAI(config).ask([{"role": "user", "content": "привет"}])
    assert answer == "Привет!"
    assert captured["url"] == "http://pc:11434/api/chat"
    assert captured["payload"]["stream"] is False
    assert captured["payload"]["keep_alive"] == "24h"
    assert captured["payload"]["model"] == "test-model"
    assert captured["payload"]["messages"][0]["role"] == "system"
    assert captured["payload"]["messages"][-1]["content"] == "привет"


def test_bad_response(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"not json"

    monkeypatch.setattr(
        "ai.urllib.request.urlopen", lambda request, timeout=None: FakeResponse()
    )
    with pytest.raises(AIError):
        OllamaAI(config).ask([{"role": "user", "content": "привет"}])


def test_network_error(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)

    def boom(request, timeout=None):
        raise OSError("нет сети")

    monkeypatch.setattr("ai.urllib.request.urlopen", boom)
    with pytest.raises(AIError):
        OllamaAI(config).ask([{"role": "user", "content": "привет"}])


def test_resolve_url(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"message": {"content": "Конечно: https://example.com/page)."}}
            ).encode("utf-8")

    def fake_urlopen(request, timeout=None):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("ai.urllib.request.urlopen", fake_urlopen)
    assert OllamaAI(config).resolve_url("пример") == "https://example.com/page"
    assert "URL" in captured["payload"]["messages"][0]["content"]


def test_resolve_url_without_url(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps(
                {"message": {"content": "Не знаю такого сайта."}}
            ).encode("utf-8")

    monkeypatch.setattr(
        "ai.urllib.request.urlopen", lambda request, timeout=None: FakeResponse()
    )
    assert OllamaAI(config).resolve_url("пример") is None


def test_resolve_url_disabled(config) -> None:
    with pytest.raises(AIDisabled):
        OllamaAI(config).resolve_url("пример")


def test_ask_stream(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)
    lines = [
        b'{"message":{"content":"\xd0\x9f\xd1\x80\xd0\xb8\xd0\xb2\xd0\xb5\xd1\x82"}}\n',
        b'{"message":{"content":", \xd0\xbc\xd0\xb8\xd1\x80"}}\n',
        b'{"done":true}\n',
    ]

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def __iter__(self):
            return iter(lines)

    captured = {}

    def fake_urlopen(request, timeout=None):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("ai.urllib.request.urlopen", fake_urlopen)
    answer = "".join(
        OllamaAI(config).ask_stream([{"role": "user", "content": "привет"}])
    )
    assert answer == "Привет, мир"
    assert captured["payload"]["stream"] is True


def test_warm_up_disabled_does_nothing(monkeypatch, config) -> None:
    def boom(*args, **kwargs):
        raise AssertionError("urlopen не должен вызываться")

    monkeypatch.setattr("ai.urllib.request.urlopen", boom)
    OllamaAI(config).warm_up()


def test_warm_up_sends_one_token(monkeypatch, config) -> None:
    config = dataclasses.replace(config, ai_enabled=True)
    captured = {}

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return b"{}"

    def fake_urlopen(request, timeout=None):
        captured["payload"] = json.loads(request.data.decode("utf-8"))
        return FakeResponse()

    monkeypatch.setattr("ai.urllib.request.urlopen", fake_urlopen)
    OllamaAI(config).warm_up()
    assert captured["payload"]["options"]["num_predict"] == 1
