import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN
from db import init_db
from services import product_service, scheduler

from handlers import start, common, admin as admin_handlers, cards, products, admin_orders, orders, rates, customer


async def main():
    logging.basicConfig(level=logging.INFO)

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # ترتیب ثبت روترها مهمه: هندلرهای ادمین قبل از هندلرهای عمومی کاربر بیان بهتره
    dp.include_router(start.router)
    dp.include_router(common.router)
    dp.include_router(admin_handlers.router)
    dp.include_router(cards.router)
    dp.include_router(products.router)
    dp.include_router(admin_orders.router)
    dp.include_router(orders.router)
    dp.include_router(rates.router)
    dp.include_router(customer.router)

    await bot.delete_webhook(drop_pending_updates=True)

    # آیتم‌های زمان‌بندی‌شده‌ای که هنوز پست نشدن (مثلا به‌خاطر ری‌استارت ربات) رو دوباره در صف می‌ذاریم
    await scheduler.requeue_pending(bot)
    # دکمه‌های سفارش پست‌های قبلی را هم دوباره اعمال می‌کنیم.
    await product_service.restore_order_buttons(bot)

    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
