from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def admin_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="➕ افزودن محصول"), KeyboardButton(text="✏️ ویرایش محصول")],
        [KeyboardButton(text="📦 لیست محصولات")],
        [KeyboardButton(text="🧾 سفارش‌ها"), KeyboardButton(text="💳 تایید و صدور فاکتور")],
        [KeyboardButton(text="🧾 ارسال فاکتور با یوزرنیم")],
        [KeyboardButton(text="🧾 فاکتور کالای متفرقه")],
        [KeyboardButton(text="🚛 ارسال باربری")],
        [KeyboardButton(text="💳 کارت‌ها"), KeyboardButton(text="➕ افزودن کارت")],
        [KeyboardButton(text="💱 نرخ ارز")],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)