from aiogram.types import ReplyKeyboardMarkup, KeyboardButton


def customer_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🛍 محصولات")],
        [KeyboardButton(text="📦 سفارش‌های من"), KeyboardButton(text="✏️ ویرایش اطلاعات")],
        [KeyboardButton(text="🚚 درخواست ارسال"), KeyboardButton(text="💰 بدهی من")],
        [KeyboardButton(text="💱 نرخ ارز")],
        [KeyboardButton(text="📞 پشتیبانی")],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def customer_menu_texts() -> set[str]:
    return {button.text for row in customer_main_menu().keyboard for button in row}