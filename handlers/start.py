from telegram import Update
from telegram.constants import ChatType
from telegram.ext import ContextTypes

import config
from keyboards.admin import admin_main_keyboard


def is_admin(user_id: int) -> bool:
    return (
        user_id in config.ADMIN_IDS
        or user_id == config.ACCOUNTING_ADMIN_ID
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):

    if update.effective_chat.type != ChatType.PRIVATE:
        return

    user = update.effective_user

    if is_admin(user.id):

        await update.message.reply_text(
            text=(
                "🛠 پنل مدیریت\n\n"
                "یکی از گزینه‌های زیر را انتخاب کنید."
            ),
            reply_markup=admin_main_keyboard(),
        )

        return

    await update.message.reply_text(
        f"سلام {user.first_name} 👋\n\n"
        "به فروشگاه خوش اومدی 🌹"
    )