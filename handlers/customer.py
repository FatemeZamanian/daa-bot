import logging
import re

from utils import fmt_tehran
from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import Message, ReplyKeyboardRemove

from keyboards.customer import customer_main_menu
from services import order_service, product_service, rate_service, user_service

logger = logging.getLogger(__name__)

router = Router()
# هیچ‌کدوم از این هندلرها نباید توی گروه فعال بشن - این ربات فقط توی پیوی با کاربر صحبت می‌کنه
# (توی گروه فقط زیرِ پست محصولات، از طریق دکمه‌های شیشه‌ای، فعالیت می‌کنه)
router.message.filter(F.chat.type == "private")

class ProfileForm(StatesGroup):
    """گرفتن/ویرایش نام، آدرس و تلفن. وضعیت تو FSM (ترجیحاً Redis) نگه داشته میشه تا با آپدیت ربات پاک نشه."""

    full_name = State()
    address = State()
    phone = State()


async def start_profile_collection(bot, user_id: int, state: FSMContext, then_shipping: bool = False) -> bool:
    """
    گرفتنِ اطلاعاتِ کاربر (نام، آدرس، تلفن) در پیوی. فقط موقع «درخواست ارسال» و فقط
    اگه اطلاعاتش هنوز کامل نشده صدا زده میشه (فاکتورها هیچ‌وقت منتظر این اطلاعات نمی‌مونن).
    اگه پیام با موفقیت ارسال بشه True برمی‌گردونه، وگرنه (مثلا کاربر ربات رو بلاک کرده) False.
    در طول این مرحله منوی اصلی مخفی می‌مونه.

    then_shipping: اگه True باشه، به‌محض تکمیلِ اطلاعات، گزینه‌های نوع ارسال (پست/ماهکس)
    برای کاربر نمایش داده میشه.
    """
    if await state.get_state() in (ProfileForm.full_name.state, ProfileForm.address.state, ProfileForm.phone.state):
        if then_shipping:
            await state.update_data(then_shipping=True)
        return True

    await state.clear()
    await state.set_state(ProfileForm.full_name)
    await state.update_data(mode="collect", then_shipping=then_shipping)
    try:
        await bot.send_message(
            user_id,
            "📋 برای ثبت درخواست ارسال، اول چند تا اطلاعات لازم داریم "
            "(فقط یک‌بار گرفته میشه).\n\n"
            "لطفاً <b>نام و نام‌خانوادگی</b> رو بفرستید:\n"
            "(برای انصراف /cancel بزنید)",
            parse_mode="HTML",
            reply_markup=ReplyKeyboardRemove(),
        )
        return True
    except TelegramForbiddenError:
        await state.clear()
        return False


async def start_profile_edit(message: Message, state: FSMContext) -> None:
    """شروع جریان ویرایش اطلاعات کاربر در پیوی."""
    user = await user_service.get_user(message.from_user.id)
    await state.clear()
    await state.set_state(ProfileForm.full_name)
    await state.update_data(mode="edit", then_shipping=False)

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


@router.message(StateFilter(ProfileForm), F.text)
async def continue_profile_collection(message: Message, state: FSMContext):
    text = (message.text or "").strip()

    # انصراف از ویرایش/تکمیل اطلاعات
    if text in ("/cancel", "انصراف"):
        await state.clear()
        await message.answer(
            "عملیات لغو شد. ❌",
            reply_markup=customer_main_menu(),
        )
        return

    if not text:
        await message.answer("لطفاً به‌صورت متنی ارسال کنید.")
        return

    current = await state.get_state()

    if current == ProfileForm.full_name.state:
        await state.update_data(full_name=text)
        await state.set_state(ProfileForm.address)
        await message.answer("عالی 🙌 حالا <b>آدرس کامل</b> رو بفرستید:", parse_mode="HTML")

    elif current == ProfileForm.address.state:
        await state.update_data(address=text)
        await state.set_state(ProfileForm.phone)
        await message.answer("و در آخر، <b>شماره تماس</b> رو بفرستید:", parse_mode="HTML")

    elif current == ProfileForm.phone.state:
        if sum(ch.isdigit() for ch in text) < 8:
            await message.answer("شماره تماس درست نیست. لطفاً فقط شماره رو بفرستید (یا /cancel):")
            return
        data = await state.get_data()
        await user_service.complete_profile(
            message.from_user.id,
            real_name=data["full_name"],
            address=data["address"],
            phone=text,
        )
        mode = data.get("mode", "collect")
        then_shipping = bool(data.get("then_shipping"))
        await state.clear()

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

        if then_shipping:
            from handlers.freight_shipping import send_shipping_options

            await send_shipping_options(message.bot, message.from_user.id)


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
async def edit_profile(message: Message, state: FSMContext):
    await start_profile_edit(message, state)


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
        created = fmt_tehran(o.created_at)
        blocks.append(f"{title}{variant_text}\n{status} | {stage_label} | {created}")

    await message.answer("📦 سفارش‌های شما:\n\n" + "\n\n".join(blocks))


@router.message(F.text == "💰 بدهی من")
async def my_debt(message: Message):
    debt = await order_service.get_user_debt(message.from_user.id)
    if not debt["invoices"]:
        await message.answer("هیچ بدهی‌ای ندارید ✅")
        return

    blocks = []
    for n, group in enumerate(debt["invoices"], start=1):
        lines = await order_service.format_invoice_group_lines(group)
        blocks.append(f"🧾 <b>فاکتور {n}</b>\n" + "\n".join(lines))

    text = (
        "💰 <b>بدهی‌های شما</b>\n\n"
        + "\n\n".join(blocks)
        + f"\n\n━━━━━━━━━━\n💳 <b>جمع کل بدهی: {debt['total']:,.0f} تومان</b>\n\n"
        "ℹ️ هر فاکتور تا وقتی رسیدش تایید نشده، به‌عنوان بدهی حساب میشه."
    )
    await message.answer(text, parse_mode="HTML")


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
    و سفارش‌ها رو به مرحله‌ی «رسید ارسال شد» می‌بره.
    اگه پیامِ ریپلای‌شده به هیچ فاکتوری مرتبط نباشه، این هندلر کاری نمی‌کنه (سکوت می‌کنه)
    تا مزاحم بقیه‌ی استفاده‌های عادی از ریپلای در پیوی نشه.

    تغییرات نسبت به نسخه‌ی قبل:
      - سفارش‌ها «قبل از» فوروارد به‌صورت اتمیک رزرو میشن؛ پس اگه مشتری دو عکس پشت‌سرهم بفرسته،
        رسید فقط یک‌بار به گروه کارت میره (قبلاً دو بار با دو دکمه‌ی تایید می‌رفت).
      - اگه فوروارد شکست بخوره، رزرو برمی‌گرده و مشتری می‌تونه دوباره بفرسته.
      - سفارش‌های لغوشده تو مبلغِ کلِ رسید حساب نمیشن.
    """
    ref_message_id = message.reply_to_message.message_id
    orders = await order_service.claim_invoice_for_receipt(message.from_user.id, ref_message_id)
    if not orders:
        # شاید رسیدِ همین فاکتور قبلاً رسیده؛ در این حالت به مشتری بگیم، نه اینکه ساکت بمونیم
        existing = await order_service.get_orders_by_invoice(message.from_user.id, ref_message_id)
        if existing and all(o.stage >= order_service.STAGE_RECEIPT_SENT for o in existing):
            if any(o.payment_mark == "rejected" for o in existing):
                await message.answer("رسیدِ قبلیِ این فاکتور رد شده؛ منتظر بمونید تا فاکتورِ جدید براتون ارسال بشه.")
            elif all(o.payment_mark == "verified" for o in existing):
                await message.answer("✅ پرداختِ این فاکتور قبلاً تایید شده.")
            else:
                await message.answer("رسیدِ این فاکتور قبلاً دریافت شده و در حال بررسیه ✅")
        return

    order_ids = [o.id for o in orders]

    from services import card_service

    card = await card_service.get_card(orders[0].card_id)
    if card is None:
        await order_service.release_receipt_claim(order_ids)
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
            card.chat_id,
            caption,
            reply_markup=receipt_verify_keyboard(message.from_user.id, ref_message_id),
        )
    except Exception:
        logger.exception(
            "فوروارد رسید به گروه کارت (chat_id=%s, card=%s) شکست خورد",
            card.chat_id,
            card.title,
        )
        await order_service.release_receipt_claim(order_ids)
        await message.answer(
            "⚠️ مشکلی در ارسال رسید پیش اومد. لطفاً دوباره امتحان کنید یا با پشتیبانی تماس بگیرید."
        )
        return

    await message.answer("✅ رسیدتون دریافت شد و برای بررسی ارسال شد. ممنون از خریدتون 🌸")
