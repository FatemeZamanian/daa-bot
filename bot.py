import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand, ErrorEvent

from config import ADMIN_IDS, BOT_TOKEN, REDIS_URL
from services.backup_sender import run_backup_sender
from services.excel_backup import run_excel_backup_sender
from middlewares import AdminMenuResetState, EnsureUserRegistered, ProfileFormEscape
from keyboards.admin import all_menu_texts
from keyboards.customer import customer_menu_texts
from db import init_db
from services import product_service, scheduler

from handlers import start, common, admin as admin_handlers, admin_menu, cards, products, active_products, admin_orders, unpaid_invoices, shipping_settings, freight_shipping, orders, rates, customer, receipt_verification, reports, pack_invoice


logger = logging.getLogger(__name__)


async def on_error(event: ErrorEvent) -> bool:
    """
    هر خطای مدیریت‌نشده‌ی هندلرها: لاگ میشه و به کاربر جواب داده میشه تا دکمه همیشه «در حال بارگذاری»
    نمونه و ربات ساکت نشه (قبلاً فقط تو لاگ می‌اومد و کاربر هیچ واکنشی نمی‌دید).
    """
    logger.error("خطای مدیریت‌نشده در هندلر", exc_info=event.exception)
    update = event.update
    try:
        if update.callback_query:
            await update.callback_query.answer("⚠️ خطایی رخ داد. لطفاً دوباره تلاش کنید.", show_alert=True)
        elif update.message and update.message.chat.type == "private":
            await update.message.answer("⚠️ خطایی رخ داد. لطفاً دوباره تلاش کنید یا /cancel بزنید.")
    except Exception:
        pass
    return True


async def main():
    logging.basicConfig(level=logging.INFO)

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    if REDIS_URL:
        # وضعیتِ مکالمه‌ها (فرم‌های نیمه‌تمام) تو Redis ذخیره میشه تا با آپدیت/ری‌استارتِ ربات پاک نشه
        from aiogram.fsm.storage.redis import RedisStorage

        storage = RedisStorage.from_url(REDIS_URL)
    else:
        storage = MemoryStorage()
    dp = Dispatcher(storage=storage)
    dp.errors.register(on_error)

    # ثبتِ خودکارِ کاربرها با هر تعامل در پیوی (بدون نیاز به /start بعد از هر آپدیت)
    dp.message.outer_middleware(EnsureUserRegistered())
    dp.callback_query.outer_middleware(EnsureUserRegistered())
    # باید بعد از middlewareِ FSMِ خودِ aiogram (که تو ساختِ Dispatcher ثبت میشه) بیاد
    dp.update.outer_middleware(AdminMenuResetState(ADMIN_IDS, all_menu_texts()))
    dp.update.outer_middleware(ProfileFormEscape(customer_menu_texts()))

    # ترتیب ثبت روترها مهمه: هندلرهای ادمین قبل از هندلرهای عمومی کاربر بیان بهتره
    dp.include_router(start.router)
    dp.include_router(common.router)
    dp.include_router(admin_handlers.router)
    dp.include_router(admin_menu.router)
    dp.include_router(cards.router)
    dp.include_router(products.router)
    dp.include_router(active_products.router)
    dp.include_router(admin_orders.router)
    dp.include_router(pack_invoice.router)
    dp.include_router(unpaid_invoices.router)
    dp.include_router(shipping_settings.router)
    dp.include_router(freight_shipping.router)
    dp.include_router(orders.router)
    dp.include_router(rates.router)
    dp.include_router(reports.router)
    dp.include_router(customer.router)
    dp.include_router(receipt_verification.router)

    # پیام‌هایی که حین آپدیت/ری‌استارت ارسال شدن (تلگرام تا ۲۴ ساعت نگه می‌داره) از دست نمی‌رن
    await bot.delete_webhook(drop_pending_updates=False)

    # این باعث میشه تلگرام دکمه‌ی شیشه‌ای «Start» رو زیر کادر تایپ نشون بده،
    # و کاربرایی که هنوز /start نزدن راحت‌تر شروع کنن
    await bot.set_my_commands([BotCommand(command="start", description="شروع کار با ربات")])

    # آیتم‌های زمان‌بندی‌شده‌ای که هنوز پست نشدن (مثلا به‌خاطر ری‌استارت ربات) رو دوباره در صف می‌ذاریم
    await scheduler.requeue_pending(bot)
    # دکمه‌های سفارش پست‌های قبلی را هم دوباره اعمال می‌کنیم.
    await product_service.restore_order_buttons(bot)

    # ارسالِ خودکارِ بکاپ‌های دیتابیس به تلگرام (فقط اگه BACKUP_CHAT_ID تنظیم شده باشه)
    backup_task = asyncio.create_task(run_backup_sender(bot))  # noqa: F841 - رفرنس نگه داشته میشه

    # بکاپِ اکسلِ دوره‌ای (هر ۳ ساعت) به کانالِ بکاپ (فقط اگه EXCEL_BACKUP_CHAT_ID تنظیم شده باشه)
    excel_backup_task = asyncio.create_task(run_excel_backup_sender(bot))  # noqa: F841

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())