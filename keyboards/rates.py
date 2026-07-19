from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from keyboards.products import CURRENCIES


def rate_currency_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=currency, callback_data=f"rate_currency:{currency}")]
            for currency in CURRENCIES
        ]
    )
