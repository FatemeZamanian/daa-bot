import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

from config import BOT_TOKEN
from db import init_db
from services import product_service, scheduler

from handlers import start, common, admin as admin_handlers, admin_menu, cards, products, active_products, admin_orders, unpaid_invoices, shipping_settings, freight_shipping, orders, rates, customer, receipt_verification, reports, pack_invoice


async def main():
    logging.basicConfig(level=logging.INFO)

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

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

    await bot.delete_webhook(drop_pending_updates=True)

    # این باعث میشه تلگرام دکمه‌ی شیشه‌ای «Start» رو زیر کادر تایپ نشون بده،
    # و کاربرایی که هنوز /start نزدن راحت‌تر شروع کنن
    await bot.set_my_commands([BotCommand(command="start", description="شروع کار با ربات")])

    # آیتم‌های زمان‌بندی‌شده‌ای که هنوز پست نشدن (مثلا به‌خاطر ری‌استارت ربات) رو دوباره در صف می‌ذاریم
    await scheduler.requeue_pending(bot)
    # دکمه‌های سفارش پست‌های قبلی را هم دوباره اعمال می‌کنیم.
    await product_service.restore_order_buttons(bot)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())