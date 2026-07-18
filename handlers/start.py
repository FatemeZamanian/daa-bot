from aiogram import Router
from aiogram.filters import CommandStart
from aiogram.types import Message

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.customer import customer_main_menu
from services import user_service

router = Router()


@router.message(CommandStart())
async def cmd_start(message: Message):
    # ثبت/به‌روزرسانی کاربر - از این لحظه به بعد این کاربر «شناخته‌شده»‌ست و میشه بهش پیوی داد
    await user_service.register_start(
        message.from_user.id, message.from_user.username, message.from_user.full_name
    )

    if message.from_user.id in ADMIN_IDS:
        await message.answer(
            f"سلام {message.from_user.full_name} 👋\nبه پنل مدیریت فروشگاه خوش آمدید.",
            reply_markup=admin_main_menu(),
        )
    else:
        await message.answer(
            f"سلام {message.from_user.full_name} 👋\nبه فروشگاه ما خوش آمدید.",
            reply_markup=customer_main_menu(),
        )
