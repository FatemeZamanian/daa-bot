from telegram import InlineKeyboardButton
from telegram import InlineKeyboardMarkup


def admin_main_keyboard():

    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton(
                    "🆕 محصول جدید",
                    callback_data="admin:new_product",
                )
            ],
            [
                InlineKeyboardButton(
                    "📦 محصولات",
                    callback_data="admin:products",
                ),
                InlineKeyboardButton(
                    "📋 سفارش‌ها",
                    callback_data="admin:orders",
                ),
            ],
            [
                InlineKeyboardButton(
                    "⏰ زمان‌بندی‌ها",
                    callback_data="admin:schedules",
                ),
                InlineKeyboardButton(
                    "⚙ تنظیمات",
                    callback_data="admin:settings",
                ),
            ],
        ]
    )