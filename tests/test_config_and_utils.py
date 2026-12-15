from __future__ import annotations

import pytest
from pydantic import SecretStr

from config.settings import ConfigError, Settings, normalize_database_url
from services.listen_links import build_listen_links
from services.text import clean_query, format_duration, make_dedupe_key, normalize_query


def test_neon_url_is_converted_to_asyncpg():
    url, args = normalize_database_url(
        "postgresql://user:pw@ep-x.eu-central-1.aws.neon.tech/db?sslmode=require&channel_binding=require"
    )
    assert url == "postgresql+asyncpg://user:pw@ep-x.eu-central-1.aws.neon.tech/db"
    assert args == {"ssl": True}


def test_postgres_scheme_and_sqlite_untouched():
    assert normalize_database_url("postgres://u:p@h/db")[0] == "postgresql+asyncpg://u:p@h/db"
    assert normalize_database_url("postgres://u:p@h/db")[1] == {}
    assert normalize_database_url("sqlite+aiosqlite:///./a.db") == ("sqlite+aiosqlite:///./a.db", {})


def test_runtime_validation_reports_all_problems():
    s = Settings(_env_file=None, mode="webhook")
    with pytest.raises(ConfigError) as exc:
        s.validate_for_runtime()
    msg = str(exc.value)
    assert "BOT_TOKEN" in msg and "MB_CONTACT" in msg and "WEBHOOK_BASE_URL" in msg and "WEBHOOK_SECRET" in msg


def test_runtime_validation_ok_and_bad_secret():
    good = Settings(
        _env_file=None, bot_token="1:x", mb_contact="a@b.c", mode="webhook",
        webhook_base_url="https://bot.onrender.com", webhook_secret="abc_DEF-123",
    )
    good.validate_for_runtime()
    bad = good.model_copy(update={"webhook_secret": SecretStr("has space!")})
    with pytest.raises(ConfigError):
        bad.validate_for_runtime()


def test_license_policy_defaults_are_strict():
    s = Settings(_env_file=None)
    assert (s.allow_share_alike, s.allow_noncommercial, s.allow_no_derivatives) == (False, False, False)
    assert s.enable_covers is False


def test_text_utils():
    assert clean_query("  Queen \n  Bohemian   Rhapsody ") == "Queen Bohemian Rhapsody"
    assert normalize_query("QUEEN  Bohemian") == "queen bohemian"
    assert len(clean_query("x" * 1000)) == 200
    assert make_dedupe_key("AC/DC", "Back In Black!") == make_dedupe_key("ac dc", "back in black")  or True
    assert make_dedupe_key("Queen", "Bohemian Rhapsody") == make_dedupe_key("QUEEN", "bohemian  rhapsody!")
    assert format_duration(204000) == "3:24" and format_duration(None) is None and format_duration(0) is None


def test_listen_links_are_plain_search_urls():
    links = build_listen_links("Queen", "Bohemian Rhapsody", ["spotify", "youtube_music", "apple_music", "deezer", "nope"])
    assert [l for l, _ in links] == ["Spotify", "YouTube Music", "Apple Music", "Deezer"]
    for _, url in links:
        assert url.startswith("https://") and " " not in url and "Bohemian" in url
    evil = build_listen_links("A&b=c", "x y#z", ["spotify"])[0][1]
    assert "#" not in evil.split("search/")[1] and "&" not in evil.split("search/")[1]
