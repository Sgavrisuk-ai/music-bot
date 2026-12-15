"""Тексти для користувача (HTML-розмітка Telegram). Усе, що від користувача чи джерел, екранується."""
from __future__ import annotations

from html import escape

from database.models import Track
from services.licensing import Decision, DenyReason
from services.search import PageData
from services.text import format_duration

WELCOME = (
    "👋 Привіт! Я шукаю музику за назвою.\n\n"
    "Напишіть назву пісні, виконавця чи альбому — наприклад:\n"
    "<code>Queen Bohemian Rhapsody</code>\n\n"
    "Я покажу інформацію про трек і де його послухати. "
    "Аудіо я надсилаю <b>лише</b> якщо в треку є підтверджена вільна ліцензія."
)

HELP = (
    "ℹ️ <b>Як користуватись</b>\n\n"
    "• Просто напишіть назву пісні або виконавця.\n"
    "• Або команда: <code>/search Imagine Dragons Believer</code>\n"
    "• Можна так: <code>Виконавець - Назва</code> (точніший пошук).\n\n"
    "Обирайте трек зі списку, щоб побачити картку. Кнопки «Слухати на…» ведуть на "
    "пошук у сторонніх сервісах — я нічого не завантажую.\n\n"
    "⭐ «Обране» — збережені вами треки.\n\n"
    "Правовласникам: якщо ваш матеріал показано помилково — напишіть адміністратору бота, "
    "трек буде вимкнено."
)

TOO_SHORT = "Напишіть хоча б 2 символи 🙂"
EMPTY = "😕 Нічого не знайшлося. Спробуйте інакше написати назву або додайте ім'я виконавця."
SOURCE_ERROR = "⚠️ Каталог зараз не відповідає. Спробуйте ще раз за хвилину."
THROTTLED = "⏳ Занадто швидко. Зачекайте секунду."
GENERIC_ERROR = "⚠️ Щось пішло не так. Спробуйте ще раз."
STALE_BUTTON = "Ця кнопка застаріла — зробіть новий пошук."
NO_FAVORITES = "У вас ще немає збережених треків. Відкрийте трек і натисніть «⭐ В обране»."

_DENY_TEXT = {
    DenyReason.NO_LICENSE: "немає відомостей про ліцензію",
    DenyReason.LICENSE_UNVERIFIED: "ліцензію ще не підтверджено",
    DenyReason.NO_EVIDENCE: "немає доказів ліцензії",
    DenyReason.LICENSE_NOT_ALLOWED: "ліцензія не дозволяє поширення в цьому боті",
    DenyReason.ATTRIBUTION_MISSING: "немає тексту атрибуції",
    DenyReason.USE_NOT_PERMITTED: "поширення не дозволене",
    DenyReason.NO_AUDIO_URL: "джерело не надає аудіофайл",
    DenyReason.TRACK_DISABLED: "трек вимкнено",
    DenyReason.SOURCE_DISABLED: "джерело вимкнено",
    DenyReason.TRACK_NOT_FOUND: "трек не знайдено",
}


def deny_text(decision: Decision) -> str:
    return _DENY_TEXT.get(decision.reason, "недоступно") if decision.reason else "недоступно"


def format_results_text(page: PageData) -> str:
    lines = [
        f"🔎 Запит: <b>{escape(page.query)}</b>",
        f"Знайдено: {page.total} · сторінка {page.page + 1}/{page.pages}",
        "",
    ]
    size = len(page.tracks)
    start = page.page * max(size, 1)
    for i, t in enumerate(page.tracks, start=1):
        dur = format_duration(t.duration_ms)
        suffix = f" · {dur}" if dur else ""
        lines.append(f"{start + i}. <b>{escape(t.title)}</b> — {escape(t.artist)}{suffix}")
    lines.append("")
    lines.append("Оберіть трек кнопкою нижче 👇")
    return "\n".join(lines)


def format_track_card(track: Track, decision: Decision) -> str:
    lines = [f"🎵 <b>{escape(track.title)}</b>", f"👤 {escape(track.artist)}"]
    if track.album:
        lines.append(f"💿 {escape(track.album)}")
    dur = format_duration(track.duration_ms)
    if dur:
        lines.append(f"⏱ {dur}")
    if track.source:
        lines.append(f"📚 Джерело даних: {escape(track.source.display_name)}")
    lines.append("")
    if decision.allowed and track.license:
        lines.append(f"✅ Вільна ліцензія: {escape(track.license.spdx_id)} — аудіо можна отримати.")
    else:
        lines.append(f"🔒 Аудіо недоступне: {deny_text(decision)}.")
        lines.append("Скористайтесь кнопками «Слухати на…».")
    return "\n".join(lines)


def format_favorites_text(count: int) -> str:
    return f"⭐ <b>Обране</b> ({count})\nОберіть трек:"
