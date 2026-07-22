from aiogram import Router, F
from aiogram.filters import CommandStart
from aiogram.types import Message

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.customer import customer_main_menu
from services import user_service, order_service

router = Router()
# دستور /start فقط توی پیوی معنا داره - نباید توی گروه به این دستور واکنشی نشون بدیم
router.message.filter(F.chat.type == "private")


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
        return

    # اگه قبلا سفارشی ثبت کرده ولی پروفایلش کامل نشده، اول مشخصات رو می‌گیریم
    # و منوی اصلی (محصولات/سفارش‌ها/…) رو نشون نمی‌دیم تا تموم بشه.
    needs_profile = False
    if not await user_service.is_profile_completed(message.from_user.id):
        existing_orders = await order_service.get_orders_for_user(message.from_user.id)
        needs_profile = bool(existing_orders)

    if needs_profile:
        await message.answer(f"سلام {message.from_user.full_name} 👋")
        from handlers.customer import start_profile_collection

        await start_profile_collection(message.bot, message.from_user.id)
        return

    await message.answer(
        f"سلام {message.from_user.full_name} 👋\nبه فروشگاه ما خوش آمدید.\n"
        "برای دیدن محصولات قابل سفارش روی «🛍 محصولات» بزنید.\n"
        "⚠️ ثبت سفارش فقط از داخل گروه امکان‌پذیر است.",
        reply_markup=customer_main_menu(),
    )
