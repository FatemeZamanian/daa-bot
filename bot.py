import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config import BOT_TOKEN
from db import init_db

from handlers import start, common, admin as admin_handlers, products, customer, orders


async def main():
    logging.basicConfig(level=logging.INFO)

    await init_db()

    bot = Bot(token=BOT_TOKEN)
    dp = Dispatcher(storage=MemoryStorage())

    # ترتیب ثبت روترها مهمه: هندلرهای ادمین قبل از هندلرهای عمومی کاربر بیان بهتره
    dp.include_router(start.router)
    dp.include_router(common.router)
    dp.include_router(admin_handlers.router)
    dp.include_router(products.router)
    dp.include_router(orders.router)
    dp.include_router(customer.router)

    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())