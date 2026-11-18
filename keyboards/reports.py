from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

from keyboards.products import CURRENCIES


def reports_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="📥 اکسل کامل سفارش‌ها (همین الان)", callback_data="report:full_excel")],
            [InlineKeyboardButton(text="🧾 گزارش سفارش‌ها", callback_data="report:orders")],
            [
                InlineKeyboardButton(
                    text="💰 گزارش مبلغ خالص فروش به ازای هر ماه",
                    callback_data="report:monthly_net",
                )
            ],
            [
                InlineKeyboardButton(
                    text="💱 مبلغ فروش به ازای واحد ارزی", callback_data="report:by_currency"
                )
            ],
        ]
    )


def report_currency_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=currency, callback_data=f"report_currency:{currency}")]
            for currency in CURRENCIES
        ]
    )
