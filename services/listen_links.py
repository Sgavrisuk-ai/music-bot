"""Кнопки «Слухати на…» — ЛИШЕ гіперпосилання на сторінки пошуку.

Нічого не завантажується й не вбудовується, API цих сервісів не використовуються.
НЕ ПЕРЕВІРЕНО: умови сервісів щодо зовнішніх посилань та чинність форматів URL (див. SOURCES.md).
"""
from __future__ import annotations

from collections.abc import Callable
from urllib.parse import quote, quote_plus

_MAX_Q = 100

_BUILDERS: dict[str, tuple[str, Callable[[str], str]]] = {
    "spotify": ("Spotify", lambda q: f"https://open.spotify.com/search/{quote(q, safe='')}"),
    "youtube_music": ("YouTube Music", lambda q: f"https://music.youtube.com/search?q={quote_plus(q)}"),
    "apple_music": ("Apple Music", lambda q: f"https://music.apple.com/search?term={quote_plus(q)}"),
    "deezer": ("Deezer", lambda q: f"https://www.deezer.com/search/{quote(q, safe='')}"),
}


def build_listen_links(artist: str, title: str, services: list[str]) -> list[tuple[str, str]]:
    query = f"{artist} {title}".strip()[:_MAX_Q]
    out: list[tuple[str, str]] = []
    for key in services:
        entry = _BUILDERS.get(key)
        if entry:
            label, build = entry
            out.append((label, build(query)))
    return out
