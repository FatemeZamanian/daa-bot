from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def admin_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="➕ افزودن محصول")],
        [KeyboardButton(text="📦 لیست محصولات")],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)