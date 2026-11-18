"""
درخواست ارسال توسط مشتری.

مشتری از منوی «🚚 درخواست ارسال» (بعد از تکمیل اجباریِ نام/آدرس/تلفن) نوع ارسالش
(پست یا ماهکس) رو انتخاب می‌کنه؛
بلافاصله فاکتورِ هزینه‌ی همون روش (طبق هزینه‌ای که ادمین در «📮 هزینه ارسال» تنظیم
کرده) براش ارسال میشه تا پرداخت کنه.
"""

import logging

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import order_service, product_service, shipping_service, user_service

logger = logging.getLogger(__name__)

router = Router()
# این روتر مخصوصِ خودِ مشتریه (نه ادمین) و فقط توی پیوی کار می‌کنه
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")

_METHODS = {"post": "پست", "mahex": "ماهکس"}

# کاربرهایی که همین الان فاکتورِ ارسالشون در حال ساخته‌شدنه. دو کلیکِ پشت‌سرهم (قبل از اینکه دکمه‌ها
# برداشته بشن) قبلاً دو فاکتورِ هزینه‌ی ارسال می‌ساخت.
_in_progress: set[int] = set()


async def send_shipping_options(bot, chat_id: int) -> None:
    """گزینه‌های نوع ارسال (پست/ماهکس) به‌همراه هزینه‌شون رو برای کاربر می‌فرسته."""
    costs = await shipping_service.get_all_costs()
    rows = []
    for code, label in _METHODS.items():
        row = costs.get(label)
        if row is None:
            continue
        icon = "📮" if code == "post" else "🚌"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{icon} {label} — {row.price:,.0f} تومان",
                    callback_data=f"reqship:{code}",
                )
            ]
        )

    if not rows:
        await bot.send_message(
            chat_id, "⚠️ هزینه‌ی ارسال هنوز توسط ادمین تنظیم نشده. لطفاً با پشتیبانی تماس بگیرید."
        )
        return

    await bot.send_message(
        chat_id,
        "🚚 نوع ارسال رو انتخاب کنید. بعد از انتخاب، فاکتور هزینه‌ی ارسال براتون ارسال میشه تا پرداخت کنید:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.message(F.text == "🚚 درخواست ارسال")
async def request_shipping(message: Message, state: FSMContext):
    if message.from_user.id in ADMIN_IDS:
        return

    # تکمیل اطلاعات (نام/آدرس/تلفن) برای درخواست ارسال اجباریه
    if not await user_service.is_profile_completed(message.from_user.id):
        from handlers.customer import start_profile_collection

        await start_profile_collection(message.bot, message.from_user.id, state, then_shipping=True)
        return

    await send_shipping_options(message.bot, message.from_user.id)


@router.callback_query(F.data.startswith("reqship:"))
async def customer_pick_shipping_method(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id in ADMIN_IDS:
        await callback.answer("⛔ حساب ادمین نمی‌تونه درخواست ارسال ثبت کنه.", show_alert=True)
        return

    if not await user_service.is_profile_completed(callback.from_user.id):
        await callback.answer("اول باید اطلاعاتتون (نام، آدرس، تلفن) رو تکمیل کنید.", show_alert=True)
        from handlers.customer import start_profile_collection

        await start_profile_collection(callback.bot, callback.from_user.id, state, then_shipping=True)
        return

    label = _METHODS.get(callback.data.split(":", 1)[1])
    if label is None:
        await callback.answer()
        return

    if callback.from_user.id in _in_progress:
        await callback.answer("⏳ فاکتورتون در حال آماده‌سازیه، چند لحظه صبر کنید.", show_alert=True)
        return
    _in_progress.add(callback.from_user.id)
    try:
        await _create_shipping_invoice(callback, label)
    finally:
        _in_progress.discard(callback.from_user.id)


async def _create_shipping_invoice(callback: CallbackQuery, label: str) -> None:
    cost = await shipping_service.get_cost(label)
    if cost is None:
        await callback.answer("هزینه‌ی این روش هنوز تنظیم نشده.", show_alert=True)
        return

    card = await shipping_service.get_shipping_card()
    if card is None:
        await callback.answer("فعلاً امکان صدور فاکتور نیست. لطفاً با پشتیبانی تماس بگیرید.", show_alert=True)
        return

    # دکمه‌ها رو برمی‌داریم تا دوباره کلیک نشن
    try:
        await callback.message.edit_text(f"✅ نوع ارسال: {label}\nدر حال آماده‌سازیِ فاکتورتون...")
    except Exception:
        pass
    await callback.answer()

    user = callback.from_user
    shipping_product = await product_service.create_product(
        title=f"📦 هزینه ارسال ({label})",
        description=None,
        price=cost,
        currency="تومان",
        max_orders=None,
        images=[],
        card_id=card.id,
        is_misc=True,
        is_freight=True,
    )
    order, _ = await order_service.create_order(
        product_id=shipping_product.id,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
    )
    if order is None:
        await callback.message.answer("⚠️ مشکلی تو ثبت درخواست پیش اومد، دوباره امتحان کنید.")
        return

    result = await order_service.confirm_orders_and_invoice([order.id], callback.bot)
    if not result["invoiced"]:
        # سفارشِ نیمه‌کاره‌ی محصولِ مخفی هیچ‌وقت تو لیستِ تاییدِ ادمین نمیاد؛ پاکش می‌کنیم تا بی‌صاحب نمونه
        await order_service.delete_orders([order.id])
        await callback.message.answer("⚠️ ارسالِ فاکتور با مشکل مواجه شد. لطفاً چند لحظه بعد دوباره امتحان کنید.")
