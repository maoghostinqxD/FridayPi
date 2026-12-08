"""Короткие факты из Википедии, чтобы не выдумывать ответы."""

from __future__ import annotations

import json
import logging
import re
import urllib.parse
import urllib.request

logger = logging.getLogger(__name__)

USER_AGENT = "FridayPi/1.0 (Raspberry Pi voice assistant)"
_SENTENCE_RE = re.compile(r"(?<=[.!?…])\s+")


def _get_json(url: str, timeout: float) -> dict:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def shorten(text: str, max_sentences: int = 3, max_chars: int = 320) -> str:
    """Оставляет 2–3 первых предложения, чтобы ответ не был длинным."""
    text = " ".join(text.split()).replace("\u0301", "")
    result: list[str] = []
    length = 0
    for sentence in _SENTENCE_RE.split(text)[:max_sentences]:
        if result and length + len(sentence) > max_chars:
            break
        result.append(sentence)
        length += len(sentence)
    shortened = " ".join(result).strip()
    if len(shortened) > max_chars:
        shortened = shortened[:max_chars].rsplit(" ", 1)[0] + "…"
    return shortened


def wikipedia_summary(
    query: str, lang: str = "ru", timeout: float = 6.0
) -> str | None:
    query = (query or "").strip()
    if not query:
        return None
    search_url = f"https://{lang}.wikipedia.org/w/api.php?" + urllib.parse.urlencode(
        {
            "action": "query",
            "list": "search",
            "srsearch": query,
            "format": "json",
            "utf8": 1,
            "srlimit": 1,
        }
    )
    try:
        data = _get_json(search_url, timeout)
    except (OSError, ValueError) as exc:
        logger.warning("Поиск в Википедии недоступен: %s", exc)
        return None
    hits = data.get("query", {}).get("search", [])
    if not hits:
        return None
    title = hits[0]["title"]
    summary_url = (
        f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/"
        + urllib.parse.quote(title, safe="")
    )
    try:
        summary = _get_json(summary_url, timeout)
    except (OSError, ValueError) as exc:
        logger.warning("Статья Википедии недоступна: %s", exc)
        return None
    if summary.get("type") == "disambiguation":
        return None
    extract = (summary.get("extract") or "").strip()
    return extract or None


def wikipedia_answer(query: str, lang: str = "ru", timeout: float = 6.0) -> str | None:
    extract = wikipedia_summary(query, lang=lang, timeout=timeout)
    return shorten(extract) if extract else None
