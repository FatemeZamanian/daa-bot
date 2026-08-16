from aiogram import Router, F
from aiogram.types import Message

from config import ADMIN_IDS
from keyboards.admin import (
    BACK_BUTTON,
    admin_main_menu,
    cards_menu,
    freight_menu,
    invoice_type_menu,
    orders_invoices_menu,
    products_menu,
)

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")


@router.message(F.text == "📦 محصولات")
async def open_products_menu(message: Message):
    await message.answer("📦 بخش محصولات:", reply_markup=products_menu())


@router.message(F.text == "🧾 سفارش‌ها و فاکتورها")
async def open_orders_invoices_menu(message: Message):
    await message.answer("🧾 بخش سفارش‌ها و فاکتورها:", reply_markup=orders_invoices_menu())


@router.message(F.text == "🧾 صدور فاکتور")
async def open_invoice_type_menu(message: Message):
    await message.answer(
        "می‌خوای فاکتور برای یک محصول تکی صادر کنی یا برای یک پک (چند آیتم)؟",
        reply_markup=invoice_type_menu(),
    )


@router.message(F.text == "🚚 باربری و ارسال")
async def open_freight_menu(message: Message):
    await message.answer("🚚 بخش باربری و ارسال:", reply_markup=freight_menu())


@router.message(F.text == "💳 کارت‌ها")
async def open_cards_menu(message: Message):
    await message.answer("💳 بخش کارت‌ها:", reply_markup=cards_menu())


@router.message(F.text == BACK_BUTTON)
async def go_back_to_main(message: Message):
    await message.answer("منوی اصلی:", reply_markup=admin_main_menu())
