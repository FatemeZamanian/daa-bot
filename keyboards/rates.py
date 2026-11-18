from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from keyboards.products import CURRENCIES


def rate_currency_keyboard(rates: dict[str, float] | None = None) -> InlineKeyboardMarkup:
    """هر ارز یک دکمه با نرخِ فعلی‌اش؛ زدن روی دکمه یعنی «ویرایش نرخِ این ارز»."""
    rates = rates or {}
    rows = []
    for currency in CURRENCIES:
        rate = rates.get(currency)
        label = f"{currency} — {rate:,.0f} تومان ✏️" if rate else f"{currency} — ثبت نشده ✏️"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"rate_currency:{currency}")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
