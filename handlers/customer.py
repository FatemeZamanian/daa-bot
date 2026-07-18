from aiogram import Router, F
from aiogram.types import Message

router = Router()


@router.message(F.text == "🛍 محصولات")
async def show_products(message: Message):
    await message.answer(
        "محصولات فروشگاه در گروه ما منتشر می‌شن. لطفا گروه رو دنبال کنید و برای خرید "
        "روی دکمه «ثبت سفارش» زیر هر محصول بزنید 🌹"
    )


@router.message(F.text == "📞 پشتیبانی")
async def support(message: Message):
    await message.answer("پیام خودتون رو همینجا بفرستید، به زودی پاسخ داده می‌شه.")