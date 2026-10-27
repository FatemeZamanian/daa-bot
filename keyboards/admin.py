from aiogram.types import ReplyKeyboardMarkup, KeyboardButton

BACK_BUTTON = "🔙 بازگشت"


def admin_main_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="📦 محصولات")],
        [KeyboardButton(text="🧾 سفارش‌ها و فاکتورها")],
        [KeyboardButton(text="🚚 باربری و ارسال")],
        [KeyboardButton(text="💳 کارت‌ها"), KeyboardButton(text="💱 نرخ ارز")],
        [KeyboardButton(text="📊 گزارش‌گیری")],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def products_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="➕ افزودن محصول"), KeyboardButton(text="✏️ ویرایش محصول")],
        [KeyboardButton(text="📦 لیست محصولات")],
        [KeyboardButton(text="📦 محصولات فعال")],
        [KeyboardButton(text=BACK_BUTTON)],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def orders_invoices_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🧾 سفارش‌ها"), KeyboardButton(text="💳 تایید و صدور فاکتور")],
        [KeyboardButton(text="🧾 فاکتورهای پرداخت‌نشده"), KeyboardButton(text="💰 بدهکاران")],
        [KeyboardButton(text="🧾 صدور فاکتور")],
        [KeyboardButton(text=BACK_BUTTON)],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def invoice_type_menu() -> ReplyKeyboardMarkup:
    """بعد از زدنِ «🧾 صدور فاکتور»: انتخاب بین فاکتورِ یک محصول یا فاکتورِ یک پک."""
    keyboard = [
        [KeyboardButton(text="📦 فاکتور برای محصول"), KeyboardButton(text="🎁 فاکتور برای پک")],
        [KeyboardButton(text=BACK_BUTTON)],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def freight_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="🚛 ارسال باربری")],
        [KeyboardButton(text="📮 هزینه ارسال (پست/ماهکس)")],
        [KeyboardButton(text=BACK_BUTTON)],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)


def cards_menu() -> ReplyKeyboardMarkup:
    keyboard = [
        [KeyboardButton(text="💳 لیست کارت‌ها"), KeyboardButton(text="➕ افزودن کارت")],
        [KeyboardButton(text=BACK_BUTTON)],
    ]
    return ReplyKeyboardMarkup(keyboard=keyboard, resize_keyboard=True)
