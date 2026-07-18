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


async def admin_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    نمایش پنل اصلی ادمین
    """

    if update.effective_chat.type != ChatType.PRIVATE:
        await update.effective_message.reply_text(
            "پنل مدیریت فقط در گفتگوی خصوصی قابل استفاده است."
        )
        return

    if not is_admin(update.effective_user.id):
        await update.effective_message.reply_text(
            "شما اجازه دسترسی به پنل مدیریت را ندارید."
        )
        return

    await update.effective_message.reply_text(
        text=(
            "🛠 **پنل مدیریت فروشگاه**\n\n"
            "یکی از گزینه‌های زیر را انتخاب کنید."
        ),
        parse_mode="Markdown",
        reply_markup=admin_main_keyboard(),
    )


async def admin_callbacks(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    مدیریت دکمه‌های پنل ادمین
    """

    query = update.callback_query
    await query.answer()

    if not is_admin(update.effective_user.id):
        await query.answer(
            "دسترسی ندارید.",
            show_alert=True,
        )
        return

    action = query.data

    if action == "admin:new_product":

        await query.edit_message_text(
            "🆕 ساخت محصول جدید\n\n"
            "این بخش در مرحله بعد پیاده‌سازی می‌شود."
        )

    elif action == "admin:products":

        await query.edit_message_text(
            "📦 لیست محصولات\n\n"
            "این بخش هنوز آماده نشده است."
        )

    elif action == "admin:orders":

        await query.edit_message_text(
            "📋 مدیریت سفارش‌ها\n\n"
            "این بخش در مرحله بعد منتقل می‌شود."
        )

    elif action == "admin:schedules":

        await query.edit_message_text(
            "⏰ زمان‌بندی انتشار\n\n"
            "این بخش هنوز پیاده‌سازی نشده است."
        )

    elif action == "admin:settings":

        await query.edit_message_text(
            "⚙️ تنظیمات\n\n"
            "این بخش هنوز پیاده‌سازی نشده است."
        )

from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
)


def register_admin_handlers(app: Application):

    app.add_handler(
        CommandHandler(
            "admin",
            admin_start,
        )
    )

    app.add_handler(
        CallbackQueryHandler(
            admin_callbacks,
            pattern="^admin:"
        )
    )