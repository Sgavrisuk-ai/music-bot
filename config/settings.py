"""Налаштування з environment variables. Секрети ніколи не потрапляють у код."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any, Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import AliasChoices, Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

_SECRET_RE = re.compile(r"^[A-Za-z0-9_-]{1,256}$")


class ConfigError(RuntimeError):
    """Неправильна або неповна конфігурація."""


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore", case_sensitive=False
    )

    # --- Telegram ---
    bot_token: SecretStr = SecretStr("")
    mode: Literal["polling", "webhook"] = "polling"
    webhook_base_url: str = ""  # напр. https://my-bot.onrender.com
    webhook_path: str = "/webhook"
    webhook_secret: SecretStr = SecretStr("")
    host: str = "0.0.0.0"
    port: int = Field(8080, validation_alias=AliasChoices("PORT", "port"))
    admin_ids: str = ""  # через кому: 123,456

    # --- База даних ---
    database_url: str = "sqlite+aiosqlite:///./local.db"

    # --- Застосунок ---
    app_name: str = "MusicSearchBot"
    app_version: str = "0.1.0"
    mb_contact: str = ""  # email або URL для User-Agent MusicBrainz (ОБОВ'ЯЗКОВО)
    page_size: int = 5
    max_results: int = 25
    cache_ttl_seconds: int = 24 * 3600
    source_timeout_seconds: float = 15.0
    throttle_seconds: float = 1.0
    enable_covers: bool = False  # Cover Art Archive: умови не перевірено
    listen_services: str = "spotify,youtube_music,apple_music,deezer"

    # --- Ліцензійна політика (за замовчуванням усе обмежене) ---
    allow_share_alike: bool = False
    allow_noncommercial: bool = False
    allow_no_derivatives: bool = False

    log_level: str = "INFO"

    @property
    def admin_id_set(self) -> set[int]:
        out: set[int] = set()
        for part in self.admin_ids.split(","):
            part = part.strip()
            if part.isdigit():
                out.add(int(part))
        return out

    @property
    def listen_service_list(self) -> list[str]:
        return [s.strip() for s in self.listen_services.split(",") if s.strip()]

    @property
    def user_agent(self) -> str:
        return f"{self.app_name}/{self.app_version} ( {self.mb_contact} )"

    def validate_for_runtime(self) -> None:
        """Перевірка перед запуском бота (у тестах не викликається)."""
        problems: list[str] = []
        if not self.bot_token.get_secret_value():
            problems.append("BOT_TOKEN не заданий")
        if not self.mb_contact.strip():
            problems.append("MB_CONTACT не заданий (MusicBrainz вимагає контакт у User-Agent)")
        if self.mode == "webhook":
            if not self.webhook_base_url.startswith("https://"):
                problems.append("WEBHOOK_BASE_URL має починатися з https://")
            secret = self.webhook_secret.get_secret_value()
            if not _SECRET_RE.match(secret):
                problems.append(
                    "WEBHOOK_SECRET обов'язковий: 1-256 символів A-Z a-z 0-9 _ -"
                )
        if self.page_size < 1 or self.max_results < 1:
            problems.append("PAGE_SIZE і MAX_RESULTS мають бути > 0")
        if problems:
            raise ConfigError("; ".join(problems))


def normalize_database_url(url: str) -> tuple[str, dict[str, Any]]:
    """Приводить URL до async-драйвера (Neon дає postgresql://…?sslmode=require)."""
    parts = urlsplit(url)
    scheme = parts.scheme
    if scheme in ("postgres", "postgresql"):
        scheme = "postgresql+asyncpg"
    if not scheme.startswith("postgresql+asyncpg"):
        return url, {}  # sqlite та інші — без змін (urlunsplit псує sqlite:///)
    connect_args: dict[str, Any] = {}
    query = dict(parse_qsl(parts.query))
    sslmode = query.pop("sslmode", None)
    query.pop("channel_binding", None)
    if sslmode and sslmode != "disable":
        connect_args["ssl"] = True
    new_url = urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), parts.fragment))
    return new_url, connect_args


@lru_cache
def get_settings() -> Settings:
    return Settings()
