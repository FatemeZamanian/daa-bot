from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import Message

from services import order_service, user_service

router = Router()
# هیچ‌کدوم از این هندلرها نباید توی گروه فعال بشن - این ربات فقط توی پیوی با کاربر صحبت می‌کنه
# (توی گروه فقط زیرِ پست محصولات، از طریق دکمه‌های شیشه‌ای، فعالیت می‌کنه)
router.message.filter(F.chat.type == "private")

# مکالمه‌ی درون‌حافظه‌ای برای گرفتن نام/آدرس/تلفن از خریدارِ اولی
# ساختار: {user_id: {"step": "full_name" | "address" | "phone", "data": {...}}}
_pending_profile: dict[int, dict] = {}


async def start_profile_collection(bot, user_id: int) -> bool:
    """
    بعد از اولین سفارشِ موفق یک کاربر صدا زده میشه تا اطلاعاتش رو در پیوی بگیریم.
    اگه پیام با موفقیت ارسال بشه True برمی‌گردونه، وگرنه (مثلا کاربر ربات رو استارت نزده) False.
    """
    _pending_profile[user_id] = {"step": "full_name", "data": {}}
    try:
        await bot.send_message(
            user_id,
            "سلام 🌸 ممنون بابت خریدتون!\n"
            "چون این خرید اولتونه، برای تکمیل سفارش چند تا اطلاعات لازم داریم.\n\n"
            "لطفاً <b>نام و نام‌خانوادگی</b> رو بفرستید:",
            parse_mode="HTML",
        )
        return True
    except TelegramForbiddenError:
        _pending_profile.pop(user_id, None)
        return False


@router.message(lambda message: bool(message.from_user) and message.from_user.id in _pending_profile)
async def continue_profile_collection(message: Message):
    step = _pending_profile[message.from_user.id]
    text = (message.text or "").strip()
    if not text:
        await message.answer("لطفاً به‌صورت متنی ارسال کنید.")
        return

    if step["step"] == "full_name":
        step["data"]["full_name"] = text
        step["step"] = "address"
        await message.answer("عالی 🙌 حالا <b>آدرس کامل</b> رو بفرستید:", parse_mode="HTML")

    elif step["step"] == "address":
        step["data"]["address"] = text
        step["step"] = "phone"
        await message.answer("و در آخر، <b>شماره تماس</b> رو بفرستید:", parse_mode="HTML")

    elif step["step"] == "phone":
        await user_service.complete_profile(
            message.from_user.id,
            real_name=step["data"]["full_name"],
            address=step["data"]["address"],
            phone=text,
        )
        _pending_profile.pop(message.from_user.id, None)
        await message.answer("ممنون! اطلاعاتتون با موفقیت ثبت شد ✅\nسفارشتون به زودی پردازش میشه.")


@router.message(F.text == "🛍 محصولات")
async def show_products(message: Message):
    await message.answer(
        "محصولات فروشگاه در گروه منتشر می‌شن. برای ثبت سفارش، روی دکمه «🛒 ثبت سفارش» زیر هر محصول بزنید 🌹"
    )


@router.message(F.text == "📦 سفارش‌های من")
async def my_orders(message: Message):
    orders = await order_service.get_orders_for_user(message.from_user.id)
    if not orders:
        await message.answer("شما هنوز هیچ سفارشی ثبت نکرده‌اید.")
        return

    blocks = []
    for o in orders:
        product = await product_service.get_product(o.product_id)
        title = product.title if product else "(محصول حذف‌شده)"
        variant = " / ".join(x for x in [o.color, o.size] if x)
        variant_text = f" ({variant})" if variant else ""
        status = "❌ لغوشده توسط ادمین" if o.status == "cancelled" else "✅ فعال"
        created = o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "-"
        blocks.append(f"#{o.id} — {title}{variant_text}\n{status} | {created}")

    await message.answer("📦 سفارش‌های شما:\n\n" + "\n\n".join(blocks))


@router.message(F.text == "📞 پشتیبانی")
async def support(message: Message):
    await message.answer("پیام خودتون رو همینجا بفرستید، به زودی پاسخ داده می‌شه.")
