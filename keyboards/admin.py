from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def admin_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="➕ افزودن محصول"), KeyboardButton(text="✏️ ویرایش محصول")],
        [KeyboardButton(text="📦 لیست محصولات")],
        [KeyboardButton(text="🧾 سفارش‌ها"), KeyboardButton(text="💳 تایید و صدور فاکتور")],
        [KeyboardButton(text="🧾 فاکتورهای پرداخت‌نشده")],
        [KeyboardButton(text="🧾 ارسال فاکتور")],
        [KeyboardButton(text="🚛 ارسال باربری")],
        [KeyboardButton(text="💳 کارت‌ها"), KeyboardButton(text="➕ افزودن کارت")],
        [KeyboardButton(text="💱 نرخ ارز")],
        [KeyboardButton(text="📮 هزینه ارسال (پست/ماهکس)")],
        [KeyboardButton(text="📊 گزارش‌گیری")],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)