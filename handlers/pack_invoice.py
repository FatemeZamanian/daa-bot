"""
صدور فاکتور برای کالاهای داخل یک «پک».

واحد ارزیِ همه‌ی آیتم‌های یک پک یکسانه، پس فقط یک‌بار در ابتدای کار پرسیده
میشه. نرخِ تبدیل هم دیگه دستی پرسیده نمیشه - همون نرخِ ذخیره‌شده‌ی فعلی (بخش
«💱 نرخ ارز») استفاده میشه؛ فقط قبل از شروع، نرخ فعلی به ادمین یادآوری میشه
تا در صورت نیاز اول بره آپدیتش کنه.

فلو: انتخاب واحد ارزی پک -> به ازای هر آیتم: عکس، عنوان، قیمت (به همون واحد)،
کارت -> لیست یوزرنیم‌هایی که این آیتم رو سفارش دادن. بعد از هر آیتم، ادمین
انتخاب می‌کنه «➕ آیتم بعدی» یا «✅ پایان و صدور فاکتور».

موقع پایان، سفارش‌های همه‌ی آیتم‌های جمع‌شده با هم به‌عنوان یک دسته به
order_service.confirm_orders_and_invoice داده میشه؛ چون اون تابع سفارش‌ها رو
بر اساس (کاربر، کارت) گروه‌بندی می‌کنه، اگه یک کاربر چند آیتمِ پک رو سفارش داده
باشه، به‌جای چند فاکتورِ جدا، یک فاکتورِ ترکیبیِ واحد براش ارسال میشه.
"""

from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import order_service, product_service
from utils import parse_amount

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class PackInvoice(StatesGroup):
    currency = State()
    photo = State()
    title = State()
    price = State()
    card = State()
    usernames = State()


def _next_or_finish_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="➕ آیتم بعدی", callback_data="pack_invoice:add")],
            [InlineKeyboardButton(text="✅ پایان و صدور فاکتور", callback_data="pack_invoice:finish")],
        ]
    )


@router.message(F.text == "🎁 فاکتور برای پک")
async def pack_invoice_start(message: Message, state: FSMContext):
    from services import rate_service

    rates = await rate_service.get_all_rates()
    await message.answer(
        "⚠️ یادت نره! قبل از صدور فاکتور، نرخ ارزها رو چک کن (اگه نیاز به آپدیت "
        "داره، اول از «💱 نرخ ارز» بروزش کن، چون همینجا از همین نرخ‌ها استفاده میشه):\n\n"
        + rate_service.format_rates_message(rates)
    )

    await state.clear()
    await state.update_data(order_ids=[], not_found=[], items_count=0)
    await state.set_state(PackInvoice.currency)

    from keyboards.products import CURRENCIES

    rows = [[InlineKeyboardButton(text=c, callback_data=f"pack_invoice_currency:{c}")] for c in CURRENCIES]
    rows.append(
        [InlineKeyboardButton(text="تومان (بدون نیاز به نرخ ارز)", callback_data="pack_invoice_currency:تومان")]
    )
    await message.answer(
        "🎁 شروع صدور فاکتور پک.\n\nواحد ارزیِ همه‌ی آیتم‌های این پک چیه؟",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(PackInvoice.currency, F.data.startswith("pack_invoice_currency:"))
async def pack_invoice_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data.split(":", 1)[1]
    await state.update_data(currency=currency)

    text = f"✅ واحد ارزیِ پک: {currency}"
    if currency != "تومان":
        from services import rate_service

        rate = await rate_service.get_rate(currency)
        if rate:
            text += f"\nنرخ فعلی: هر {currency} = {rate:,.0f} تومان"
        else:
            text += (
                f"\n⚠️ برای «{currency}» هیچ نرخی ثبت نشده! اول از «💱 نرخ ارز» یه نرخ "
                "براش ثبت کن، وگرنه سفارش‌های این پک موقع صدور فاکتور رد میشن."
            )

    await callback.message.edit_text(text)
    await state.set_state(PackInvoice.photo)
    await callback.message.answer("یک عکس برای آیتمِ اول بفرست.\n(هر زمان خواستید /cancel رو بزنید تا کل پک لغو بشه)")
    await callback.answer()


@router.message(PackInvoice.photo, F.photo)
async def pack_invoice_photo(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id
    await state.update_data(image=file_id)
    await state.set_state(PackInvoice.title)
    await message.answer("عنوان این آیتم رو بفرست:")


@router.message(PackInvoice.photo)
async def pack_invoice_photo_invalid(message: Message):
    await message.answer("لطفاً یک عکس بفرست.")


@router.message(PackInvoice.title)
async def pack_invoice_title(message: Message, state: FSMContext):
    data = await state.get_data()
    title = (message.text or "").strip()
    if not title:
        await message.answer("لطفاً عنوان رو به‌صورت متن بفرست.")
        return
    await state.update_data(title=title)
    await state.set_state(PackInvoice.price)
    await message.answer(f"قیمتِ این آیتم رو به {data['currency']} بفرست (فقط عدد):")


@router.message(PackInvoice.price)
async def pack_invoice_price(message: Message, state: FSMContext):
    price = parse_amount(message.text)
    if price is None:
        await message.answer("مبلغ نامعتبره. فقط یک عدد مثبت بفرست، مثلاً: 500000")
        return

    await state.update_data(price=price)
    await _ask_pack_invoice_card(message, state)


async def _ask_pack_invoice_card(message: Message, state: FSMContext) -> None:
    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await message.answer(
            "هیچ کارت فعالی وجود نداره. اول از «➕ افزودن کارت» یکی بساز، بعد دوباره امتحان کن."
        )
        await state.clear()
        return

    await state.set_state(PackInvoice.card)
    await message.answer(
        "واریزی این آیتم به کدوم کارت انجام بشه؟",
        reply_markup=card_select_keyboard(cards, callback_prefix="pack_invoice_card"),
    )


@router.callback_query(PackInvoice.card, F.data.startswith("pack_invoice_card:"))
async def pack_invoice_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    await state.update_data(card_id=card_id)
    await state.set_state(PackInvoice.usernames)
    await callback.message.edit_text("✅ کارت انتخاب شد.")
    await callback.message.answer(
        "حالا یوزرنیمِ کسایی که این آیتم رو سفارش دادن رو بفرست؛ هر کدوم تو یک خط جدا "
        "(با @ یا بدون @ فرقی نداره)."
    )
    await callback.answer()


@router.message(PackInvoice.usernames)
async def pack_invoice_usernames(message: Message, state: FSMContext):
    raw_lines = [line.strip().lstrip("@") for line in (message.text or "").splitlines()]
    usernames = [u for u in raw_lines if u]
    if not usernames:
        await message.answer("هیچ یوزرنیمی پیدا نکردم. دوباره بفرست، هر کدوم تو یک خط جدا.")
        return

    data = await state.get_data()

    from services import user_service
    from config import ADMIN_IDS

    resolved: list[tuple[str, int, str | None]] = []  # (username, user_id, full_name)
    not_found = []
    admin_blocked = []
    for u in usernames:
        bot_user = await user_service.find_by_username(u)
        if bot_user is None:
            not_found.append(u)
        elif bot_user.user_id in ADMIN_IDS:
            admin_blocked.append(bot_user.username or u)
        else:
            resolved.append((bot_user.username or u, bot_user.user_id, bot_user.full_name))

    product = await product_service.create_product(
        title=data["title"],
        description=None,
        price=data["price"],
        currency=data["currency"],
        max_orders=None,
        images=[data["image"]],
        card_id=data["card_id"],
        is_misc=True,
    )

    new_order_ids = []
    for username, user_id, full_name in resolved:
        order, order_status = await order_service.create_order(
            product_id=product.id,
            user_id=user_id,
            username=username,
            full_name=full_name,
        )
        if order is not None:
            new_order_ids.append(order.id)

    order_ids = data.get("order_ids", [])
    order_ids.extend(new_order_ids)
    not_found_all = data.get("not_found", [])
    not_found_all.extend(not_found)
    admin_blocked_all = data.get("admin_blocked", [])
    admin_blocked_all.extend(admin_blocked)
    items_count = data.get("items_count", 0) + 1

    # فقط کلیدهای انباشتی + واحد ارزیِ پک (که برای کل پک ثابته) رو نگه می‌داریم؛
    # بقیه‌ی داده‌های این آیتم (عکس/عنوان/قیمت/کارت) دیگه لازم نیستن
    await state.set_data(
        {
            "order_ids": order_ids,
            "not_found": not_found_all,
            "admin_blocked": admin_blocked_all,
            "items_count": items_count,
            "currency": data["currency"],
        }
    )

    summary = f"✅ آیتم شماره {items_count} ثبت شد ({len(new_order_ids)} نفر)."
    if not_found:
        summary += "\n⚠️ پیدا نشدن: " + ", ".join(f"@{u}" for u in not_found)
    if admin_blocked:
        summary += "\n⛔ حساب ادمین بودن (فاکتور نگرفتن): " + ", ".join(f"@{u}" for u in admin_blocked)

    await message.answer(summary, reply_markup=_next_or_finish_keyboard())


@router.callback_query(F.data == "pack_invoice:add")
async def pack_invoice_add_item(callback: CallbackQuery, state: FSMContext):
    await state.set_state(PackInvoice.photo)
    await callback.message.edit_text("➕ آیتم بعدی اضافه میشه.")
    await callback.message.answer("یک عکس برای این آیتم بفرست:")
    await callback.answer()


@router.callback_query(F.data == "pack_invoice:finish")
async def pack_invoice_finish(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    order_ids = data.get("order_ids", [])
    not_found_all = data.get("not_found", [])
    admin_blocked_all = data.get("admin_blocked", [])
    items_count = data.get("items_count", 0)
    await state.clear()

    await callback.message.edit_text("⏳ در حال صدور فاکتورهای پک...")
    await callback.answer()

    if not order_ids:
        await callback.message.answer("هیچ سفارشی برای فاکتور کردن ثبت نشده بود؛ پک لغو شد.")
        return

    result = await order_service.confirm_orders_and_invoice(order_ids, callback.bot, rate_override=None)

    # سفارش‌های محصولاتِ مخفیِ پک که فاکتورشون ارسال نشد هیچ‌وقت تو لیستِ تایید نمیان؛ پاکشون می‌کنیم
    invoiced_ids = {o.id for o in result["invoiced"]}
    leftover = [i for i in order_ids if i not in invoiced_ids]
    if leftover:
        await order_service.delete_orders(leftover)

    lines = [f"🎁 پک با {items_count} آیتم پردازش شد."]
    if result["invoiced"]:
        invoiced_users = {o.user_id for o in result["invoiced"]}
        lines.append(f"✅ فاکتور برای {len(invoiced_users)} نفر ارسال شد.")
    if not_found_all:
        lines.append(
            f"⚠️ {len(not_found_all)} یوزرنیم پیدا نشد (احتمالاً /start نزدن): "
            + ", ".join(f"@{u}" for u in not_found_all)
        )
    if admin_blocked_all:
        lines.append(
            f"⛔ {len(admin_blocked_all)} یوزرنیم حساب ادمین بودن و فاکتور نگرفتن: "
            + ", ".join(f"@{u}" for u in admin_blocked_all)
        )
    if result["skipped_no_card"]:
        lines.append(f"⚠️ {len(result['skipped_no_card'])} سفارش بدون کارتِ مشخص‌شده رد شدن.")
    if result["skipped_no_rate"]:
        lines.append(
            f"⚠️ {len(result['skipped_no_rate'])} سفارش به‌خاطر نبودِ نرخ ارز رد (و حذف) شدن. "
            "از «💱 نرخ ارز» نرخ رو ثبت کن و فاکتورِ پک رو دوباره بساز."
        )
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(
            f"⚠️ ارسال فاکتور به پیویِ {total_failed} سفارش شکست خورد (حذف شدن؛ بعد از رفعِ مشکل دوباره بساز)."
        )

    await callback.message.answer("\n\n".join(lines))