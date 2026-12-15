from __future__ import annotations

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from database.models import Track
from services.licensing import Decision
from services.search import PageData


def _label(track: Track, number: int) -> str:
    return f"{number}. {track.artist} — {track.title}"[:60]


def results_keyboard(page: PageData, page_size: int) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    start = page.page * page_size
    for i, t in enumerate(page.tracks, start=1):
        rows.append(
            [
                InlineKeyboardButton(
                    text=_label(t, start + i),
                    callback_data=f"tr:{t.id}:{page.search_id}:{page.page}",
                )
            ]
        )
    nav: list[InlineKeyboardButton] = []
    if page.page > 0:
        nav.append(InlineKeyboardButton(text="◀️", callback_data=f"pg:{page.search_id}:{page.page - 1}"))
    nav.append(InlineKeyboardButton(text=f"{page.page + 1}/{page.pages}", callback_data="noop"))
    if page.page < page.pages - 1:
        nav.append(InlineKeyboardButton(text="▶️", callback_data=f"pg:{page.search_id}:{page.page + 1}"))
    if page.pages > 1:
        rows.append(nav)
    return InlineKeyboardMarkup(inline_keyboard=rows)


def track_keyboard(
    track: Track,
    decision: Decision,
    links: list[tuple[str, str]],
    search_id: int,
    page: int,
    is_fav: bool,
) -> InlineKeyboardMarkup:
    rows: list[list[InlineKeyboardButton]] = []
    if decision.allowed:
        rows.append([InlineKeyboardButton(text="🎵 Отримати аудіо", callback_data=f"au:{track.id}")])
    if links:
        row: list[InlineKeyboardButton] = []
        for label, url in links:
            row.append(InlineKeyboardButton(text=f"Слухати: {label}", url=url))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row:
            rows.append(row)
    fav_text = "💔 Прибрати з обраного" if is_fav else "⭐ В обране"
    rows.append(
        [InlineKeyboardButton(text=fav_text, callback_data=f"fv:{track.id}:{search_id}:{page}")]
    )
    if search_id:
        rows.append(
            [InlineKeyboardButton(text="⬅️ До списку", callback_data=f"pg:{search_id}:{page}")]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def favorites_keyboard(tracks: list[Track]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=_label(t, i), callback_data=f"tr:{t.id}:0:0")]
        for i, t in enumerate(tracks, start=1)
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)
