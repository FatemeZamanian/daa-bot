import logging
import re

from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import Message, ReplyKeyboardRemove

from keyboards.customer import customer_main_menu
from services import order_service, product_service, rate_service, user_service

logger = logging.getLogger(__name__)

router = Router()
# هیچ‌کدوم از این هندلرها نباید توی گروه فعال بشن - این ربات فقط توی پیوی با کاربر صحبت می‌کنه
# (توی گروه فقط زیرِ پست محصولات، از طریق دکمه‌های شیشه‌ای، فعالیت می‌کنه)
router.message.filter(F.chat.type == "private")

# مکالمه‌ی درون‌حافظه‌ای برای گرفتن/ویرایش نام/آدرس/تلفن
# ساختار: {user_id: {"step": "full_name" | "address" | "phone", "data": {...}, "mode": "collect" | "edit"}}
_pending_profile: dict[int, dict] = {}


async def start_profile_collection(
    bot,
    user_id: int,
    pending_order_ids: list[int] | None = None,
    rate_override: float | None = None,
) -> bool:
    """
    بعد از هر سفارشِ کاربری که هنوز پروفایلش کامل نشده صدا زده میشه تا اطلاعاتش رو در پیوی بگیریم.
    اگه پیام با موفقیت ارسال بشه True برمی‌گردونه، وگرنه (مثلا کاربر ربات رو استارت نزده) False.
    در طول این مرحله منوی اصلی (محصولات/سفارش‌ها/…) مخفی می‌مونه.

    اگه کاربر همین الان وسط جواب دادن به این سوالاته (مثلا قبل از تموم کردن، یه سفارش
    دیگه هم ثبت کرده)، دوباره از اول شروع نمی‌کنیم و پیشرفتش رو پاک نمی‌کنیم؛ فقط
    شناسه‌ی سفارش‌های جدید رو هم به لیستِ در-انتظار اضافه می‌کنیم تا بعداً فاکتور
    یک‌جا براش ارسال بشه.

    pending_order_ids: شناسه‌ی سفارش‌هایی که منتظرِ تکمیل پروفایل کاربر مونده‌ن.
    اگه داده بشه، همین که کاربر اطلاعاتش رو کامل کرد، فاکتورِ همین سفارش‌ها بدون
    نیاز به دخالتِ دوباره‌ی ادمین، بلافاصله براش ارسال میشه.
    """
    if user_id in _pending_profile:
        if pending_order_ids:
            existing_ids = _pending_profile[user_id].setdefault("pending_order_ids", [])
            for oid in pending_order_ids:
                if oid not in existing_ids:
                    existing_ids.append(oid)
            if rate_override is not None:
                _pending_profile[user_id]["rate_override"] = rate_override
        return True

    _pending_profile[user_id] = {
        "step": "full_name",
        "data": {},
        "mode": "collect",
        "pending_order_ids": list(pending_order_ids) if pending_order_ids else [],
        "rate_override": rate_override,
    }
    try:
        await bot.send_message(
            user_id,
            "سلام 🌸 ممنون بابت خریدتون!\n"
            "برای تکمیل سفارش چند تا اطلاعات لازم داریم.\n\n"
            "لطفاً <b>نام و نام‌خانوادگی</b> رو بفرستید:",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        return True
    except TelegramForbiddenError:
        _pending_profile.pop(user_id, None)
        return False


async def start_profile_edit(message: Message) -> None:
    """شروع جریان ویرایش اطلاعات کاربر در پیوی."""
    user = await user_service.get_user(message.from_user.id)
    _pending_profile[message.from_user.id] = {"step": "full_name", "data": {}, "mode": "edit"}

    current = ""
    if user and user.profile_completed:
        current = (
            "📋 اطلاعات فعلی شما:\n"
            f"• نام: {user.real_name or '—'}\n"
            f"• آدرس: {user.address or '—'}\n"
            f"• تلفن: {user.phone or '—'}\n\n"
        )

    await message.answer(
        f"{current}"
        "برای ویرایش، لطفاً <b>نام و نام‌خانوادگی</b> جدید رو بفرستید:\n"
        "(برای انصراف /cancel بزنید)",
        parse_mode="HTML",
        reply_markup=ReplyKeyboardRemove(),
    )


@router.message(
    F.text,
    lambda message: bool(message.from_user) and message.from_user.id in _pending_profile,
)
async def continue_profile_collection(message: Message):
    text = (message.text or "").strip()

    # انصراف از ویرایش/تکمیل اطلاعات
    if text in ("/cancel", "انصراف"):
        _pending_profile.pop(message.from_user.id, None)
        await message.answer(
            "عملیات لغو شد. ❌",
            reply_markup=customer_main_menu(),
        )
        return

    step = _pending_profile[message.from_user.id]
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
        mode = step.get("mode", "collect")
        pending_order_ids = step.get("pending_order_ids") or []
        rate_override = step.get("rate_override")
        _pending_profile.pop(message.from_user.id, None)

        if mode == "edit":
            await message.answer(
                "اطلاعاتتون با موفقیت به‌روزرسانی شد ✅",
                reply_markup=customer_main_menu(),
            )
            return

        await message.answer(
            "ممنون! اطلاعاتتون با موفقیت ثبت شد ✅",
            reply_markup=customer_main_menu(),
        )

        # حالا که کاربر «شناخته‌شده» و پروفایلش کامله، دیگه لازم نیست ادمین دوباره
        # روی تایید بزنه؛ فاکتور سفارش‌هایی که منتظر همین اطلاعات بودن رو همین الان
        # می‌فرستیم
        if pending_order_ids:
            await order_service.confirm_orders_and_invoice(
                pending_order_ids, message.bot, rate_override=rate_override
            )
        else:
            await message.answer("سفارشتون به زودی پردازش میشه.")


@router.message(F.text == "🛍 محصولات")
async def show_products(message: Message):
    """لیست محصولات قابل سفارش را فقط برای مشاهده در پیوی نشان می‌دهد (بدون دکمه ثبت سفارش)."""
    products = await product_service.get_available_products()
    if not products:
        await message.answer("در حال حاضر محصولی برای سفارش موجود نیست. کمی بعد دوباره سر بزنید 🌹")
        return

    await message.answer(
        f"🛍 {len(products)} محصول قابل سفارش:\n"
        "⚠️ برای ثبت سفارش به گروه مراجعه کنید و از دکمه‌های زیر پست محصول استفاده کنید."
    )

    for product in products:
        images = product_service.get_images(product)
        caption = await product_service.build_caption(product)

        if images:
            if len(images) == 1:
                await message.answer_photo(images[0])
            else:
                from aiogram.types import InputMediaPhoto

                media = [InputMediaPhoto(media=img) for img in images]
                await message.answer_media_group(media)

            await message.answer(caption, parse_mode="HTML")
        else:
            await message.answer(caption, parse_mode="HTML")


@router.message(F.text == "✏️ ویرایش اطلاعات")
async def edit_profile(message: Message):
    await start_profile_edit(message)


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
        stage_label = order_service.STAGE_LABELS.get(o.stage, "")
        created = o.created_at.strftime("%Y-%m-%d %H:%M") if o.created_at else "-"
        blocks.append(f"{title}{variant_text}\n{status} | {stage_label} | {created}")

    await message.answer("📦 سفارش‌های شما:\n\n" + "\n\n".join(blocks))


@router.message(F.text == "💱 نرخ ارز")
async def show_rates(message: Message):
    rates = await rate_service.get_all_rates()
    await message.answer(rate_service.format_rates_message(rates))


@router.message(F.text == "📞 پشتیبانی")
async def support(message: Message):
    await message.answer("پیام خودتون رو همینجا بفرستید، به زودی پاسخ داده می‌شه.")


@router.message(F.reply_to_message, F.photo | F.document)
async def handle_receipt(message: Message):
    """
    وقتی کاربر روی پیامِ فاکتور Reply می‌کنه و عکس/فایل رسید رو می‌فرسته، این هندلر
    سفارش(های) مرتبط رو پیدا می‌کنه، رسید رو به گروه/کانالِ همون کارت فوروارد می‌کنه
    و وضعیت پرداخت رو paid می‌کنه.
    اگه پیامِ ریپلای‌شده به هیچ فاکتوری مرتبط نباشه، این هندلر کاری نمی‌کنه (سکوت می‌کنه)
    تا مزاحم بقیه‌ی استفاده‌های عادی از ریپلای در پیوی نشه.
    """
    orders = await order_service.find_invoiced_orders_by_message(
        message.from_user.id, message.reply_to_message.message_id
    )
    if not orders:
        return

    from services import card_service

    card = await card_service.get_card(orders[0].card_id)
    if card is None:
        await message.answer("⚠️ کارتِ این فاکتور دیگه در دسترس نیست، لطفاً با پشتیبانی تماس بگیرید.")
        return

    product_titles = []
    total = 0.0
    shipping_method = None
    for o in orders:
        product = await product_service.get_product(o.product_id)
        title = product.title if product else "کالا"
        product_titles.append(title)
        amount = (o.invoiced_amount or 0) + (o.penalty_amount or 0)
        total += amount
        m = re.match(r"📦 هزینه ارسال \((.+)\)", title)
        if m:
            shipping_method = m.group(1)

    who = f"@{message.from_user.username}" if message.from_user.username else message.from_user.full_name
    lines = ["🧾 رسید پرداخت جدید", f"👤 {who}"]
    if shipping_method:
        lines.append(f"🚚 نوع دریافت: {shipping_method}")
    lines.append("")
    for o, title in zip(orders, product_titles):
        amount = (o.invoiced_amount or 0) + (o.penalty_amount or 0)
        lines.append(f"• {title} — {amount:,.0f} تومان")
    lines += ["", f"💰 مبلغ کل: {total:,.0f} تومان"]
    caption = "\n".join(lines)

    from keyboards.cards import receipt_verify_keyboard

    try:
        await message.forward(card.chat_id)
        await message.bot.send_message(
            card.chat_id, caption, reply_markup=receipt_verify_keyboard([o.id for o in orders])
        )
    except Exception:
        logger.exception(
            "فوروارد رسید به گروه کارت (chat_id=%s, card=%s) شکست خورد",
            card.chat_id,
            card.title,
        )
        await message.answer(
            "⚠️ مشکلی در ارسال رسید پیش اومد. لطفاً دوباره امتحان کنید یا با پشتیبانی تماس بگیرید."
        )
        return

    await order_service.mark_orders_paid([o.id for o in orders])
    await message.answer("✅ رسیدتون دریافت شد و برای بررسی ارسال شد. ممنون از خریدتون 🌸")