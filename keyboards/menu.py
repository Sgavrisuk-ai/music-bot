from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

BTN_SEARCH = "🔎 Пошук"
BTN_FAVORITES = "⭐ Обране"
BTN_HELP = "ℹ️ Допомога"
MENU_TEXTS = {BTN_SEARCH, BTN_FAVORITES, BTN_HELP}


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=BTN_SEARCH), KeyboardButton(text=BTN_FAVORITES)],
                  [KeyboardButton(text=BTN_HELP)]],
        resize_keyboard=True,
        input_field_placeholder="Назва пісні або виконавець",
    )
