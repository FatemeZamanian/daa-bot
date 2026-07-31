import json
import logging

from aiogram import Router, F
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from services import order_service, product_service, shipping_service

logger = logging.getLogger(__name__)

router = Router()
# این روتر مخصوصِ خودِ مشتریه (نه ادمین) و فقط توی پیوی کار می‌کنه
router.callback_query.filter(F.message.chat.type == "private")

_METHOD_LABELS = {"post": "پست", "mahex": "ماهکس", "inperson": "حضوری", "courier": "پیک"}


def _shipping_method_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="📮 پست", callback_data=f"cfship:{order_id}:post"),
                InlineKeyboardButton(text="🚌 ماهکس", callback_data=f"cfship:{order_id}:mahex"),
            ],
            [
                InlineKeyboardButton(text="🏢 مراجعه حضوری", callback_data=f"cfship:{order_id}:inperson"),
                InlineKeyboardButton(text="🏍 پیک", callback_data=f"cfship:{order_id}:courier"),
            ],
        ]
    )


async def send_shipping_method_prompt(bot, freight_order) -> bool:
    """
    بعد از اینکه ادمین اطلاعاتِ اولیه‌ی باربری رو ثبت کرد، این تابع از خودِ مشتری
    (نه ادمین) می‌پرسه که نوع ارسالش چیه. خروجی: آیا پیام با موفقیت به پیویِ
    مشتری ارسال شد یا نه.
    """
    try:
        await bot.send_message(
            freight_order.user_id,
            "📦 برای تکمیل فاکتورِ باربری‌تون، لطفاً نوع ارسال رو انتخاب کنید:",
            reply_markup=_shipping_method_keyboard(freight_order.id),
        )
        return True
    except Exception:
        logger.warning(
            "ارسال پیامِ انتخابِ نوع ارسال به user_id=%s شکست خورد", freight_order.user_id
        )
        return False


async def finalize_freight_invoice(bot, freight_order, method_label: str, shipping_price: float) -> None:
    """
    بعد از مشخص‌شدنِ نوع ارسال (چه توسط انتخابِ مستقیمِ مشتری، چه بعد از اینکه
    ادمین هزینه‌ی پیک رو وارد کرد)، در صورت نیاز یک سفارشِ «هزینه ارسال» هم می‌سازه
    و همه رو با هم (یک فاکتورِ ترکیبی) برای مشتری می‌فرسته.
    """
    order_ids = [freight_order.id]

    product = await product_service.get_product(freight_order.product_id)
    images = []
    if product and product.images:
        try:
            images = json.loads(product.images)
        except Exception:
            images = []

    shipping_product = await product_service.create_product(
        title=f"📦 هزینه ارسال ({method_label})",
        description=None,
        price=shipping_price or 0,
        currency="تومان",
        max_orders=None,
        images=images,
        card_id=product.card_id if product else None,
        is_misc=True,
        is_freight=True,
    )
    shipping_order, _ = await order_service.create_order(
        product_id=shipping_product.id,
        user_id=freight_order.user_id,
        username=freight_order.username,
        full_name=freight_order.full_name,
    )
    if shipping_order is not None:
        order_ids.append(shipping_order.id)

    await order_service.confirm_orders_and_invoice(order_ids, bot)


@router.callback_query(F.data.startswith("cfship:"))
async def customer_pick_shipping_method(callback: CallbackQuery):
    try:
        _, order_id_str, code = callback.data.split(":")
        order_id = int(order_id_str)
    except (ValueError, IndexError):
        await callback.answer("داده‌ی نامعتبر.", show_alert=True)
        return

    order = await order_service.get_order(order_id)
    if (
        order is None
        or order.user_id != callback.from_user.id
        or order.status != "active"
        or order.stage != order_service.STAGE_SELECTED
    ):
        await callback.answer("این فاکتور دیگه معتبر نیست یا قبلاً براش اقدام شده.", show_alert=True)
        return

    method_label = _METHOD_LABELS.get(code)
    if method_label is None:
        await callback.answer()
        return

    if method_label == "پیک":
        await callback.message.edit_text(
            "🏍 نوع ارسال: پیک (هماهنگی و هزینه‌ش با خودتون)\nدر حال آماده‌سازیِ فاکتورتون..."
        )
        await callback.answer()
        await finalize_freight_invoice(callback.bot, order, method_label, 0)
        return

    if method_label == "حضوری":
        await callback.message.edit_text("🏢 نوع ارسال: مراجعه حضوری (بدون هزینه‌ی اضافه)\nدر حال آماده‌سازیِ فاکتورتون...")
        await callback.answer()
        await finalize_freight_invoice(callback.bot, order, method_label, 0)
        return

    # پست یا ماهکس
    cost = await shipping_service.get_cost(method_label)
    if cost is None:
        await callback.message.edit_text(
            f"⚠️ هزینه‌ی «{method_label}» هنوز توسط ادمین تنظیم نشده. لطفاً با پشتیبانی تماس بگیرید."
        )
        await callback.answer()
        return

    await callback.message.edit_text(f"✅ نوع ارسال: {method_label}\nدر حال آماده‌سازیِ فاکتورتون...")
    await callback.answer()
    await finalize_freight_invoice(callback.bot, order, method_label, cost)