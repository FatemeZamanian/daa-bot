from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import order_service, product_service

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


def _order_text(order, product_title: str) -> str:
    variant = " / ".join(x for x in [order.color, order.size] if x)
    variant_text = f" ({variant})" if variant else ""
    name = f"@{order.username}" if order.username else (order.full_name or str(order.user_id))
    created = order.created_at.strftime("%Y-%m-%d %H:%M") if order.created_at else "-"
    return f"🧾 سفارش #{order.id}\n📦 {product_title}{variant_text}\n👤 {name} — {order.user_id}\n🕒 {created}"


def _cancel_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="❌ لغو سفارش", callback_data=f"admin_cancel_order:{order_id}")]
        ]
    )


@router.message(F.text == "🧾 سفارش‌ها")
async def list_recent_orders(message: Message):
    orders = await order_service.get_recent_active_orders(limit=20)
    if not orders:
        await message.answer("سفارش فعالی ثبت نشده است.")
        return

    await message.answer(f"🧾 {len(orders)} سفارش فعال اخیر (فقط ادمین‌ها می‌تونن لغو کنن):")
    for o in orders:
        product = await product_service.get_product(o.product_id)
        title = product.title if product else "(محصول حذف‌شده)"
        await message.answer(_order_text(o, title), reply_markup=_cancel_keyboard(o.id))


@router.callback_query(F.data.startswith("admin_cancel_order:"))
async def cancel_order_callback(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])

    order = await order_service.cancel_order(order_id)
    if order is None:
        await callback.answer("این سفارش پیدا نشد یا قبلا لغو شده.", show_alert=True)
        return

    from handlers.orders import refresh_product_message

    await refresh_product_message(callback.bot, order.product_id)

    try:
        await callback.bot.send_message(
            order.user_id,
            "متاسفانه سفارش شما توسط ادمین لغو شد 🙏 برای اطلاعات بیشتر با پشتیبانی در ارتباط باشید.",
        )
    except Exception:
        pass

    await callback.message.edit_text(callback.message.text + "\n\n❌ لغو شد توسط ادمین.")
    await callback.answer("سفارش لغو شد ✅")
