from __future__ import annotations

import re
import unicodedata

MAX_QUERY_LEN = 200
_WS = re.compile(r"\s+")
_PUNCT = re.compile(r"[^\w\s]", re.UNICODE)


def clean_query(raw: str | None) -> str:
    text = unicodedata.normalize("NFKC", raw or "")
    text = _WS.sub(" ", text).strip()
    return text[:MAX_QUERY_LEN]


def normalize_query(raw: str | None) -> str:
    return clean_query(raw).casefold()


def _norm_part(value: str) -> str:
    text = unicodedata.normalize("NFKC", value or "").casefold()
    text = _PUNCT.sub("", text)
    return _WS.sub(" ", text).strip()


def make_dedupe_key(artist: str, title: str) -> str:
    return f"{_norm_part(artist)}|{_norm_part(title)}"[:600]


def format_duration(duration_ms: int | None) -> str | None:
    if not duration_ms or duration_ms <= 0:
        return None
    total = round(duration_ms / 1000)
    return f"{total // 60}:{total % 60:02d}"
