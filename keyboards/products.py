from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# واحدهای ارزی قابل انتخاب برای قیمت‌گذاری محصول
CURRENCIES = ["لیر", "درهم", "پوند", "یورو", "دلار"]


def currency_select_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=currency, callback_data=f"currency:{currency}")]
            for currency in CURRENCIES
        ]
    )


def images_done_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✅ پایان ارسال عکس‌ها", callback_data="images_done")]]
    )


def yes_no_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ بله", callback_data=f"{prefix}:yes"),
                InlineKeyboardButton(text="❌ خیر", callback_data=f"{prefix}:no"),
            ]
        ]
    )


def confirm_product_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ تایید و ارسال به گروه", callback_data="product_confirm")],
            [InlineKeyboardButton(text="❌ لغو", callback_data="product_cancel")],
        ]
    )