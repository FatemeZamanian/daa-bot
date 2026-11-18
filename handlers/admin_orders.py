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


class ConfirmOrders(StatesGroup):
    pick_product = State()
    selecting = State()


class SendInvoice(StatesGroup):
    photo = State()
    title = State()
    currency = State()
    price = State()
    card = State()
    usernames = State()


class FreightInvoice(StatesGroup):
    photo = State()
    price = State()
    card = State()
    username = State()


async def _cleanup_unissued(order_ids: list[int], result: dict) -> list[int]:
    """
    سفارش‌هایی که برای محصولِ مخفیِ فاکتور (کالای متفرقه/باربری) ساخته شدن ولی فاکتورشون ارسال نشد
    (مثلاً کاربر ربات رو بلاک کرده یا نرخ ارز نبوده) هیچ‌وقت تو لیستِ «تایید و صدور فاکتور» نمیان؛
    اگه بمونن برای همیشه به‌عنوان «سفارش فعالِ فاکتورنشده» تو گزارش‌ها می‌مونن. پاکشون می‌کنیم؛
    ادمین بعد از رفعِ مشکل فاکتور رو دوباره می‌سازه.
    """
    invoiced_ids = {o.id for o in result["invoiced"]}
    leftover = [i for i in order_ids if i not in invoiced_ids]
    if leftover:
        await order_service.delete_orders(leftover)
    return leftover


def _order_text(order, product_title: str) -> str:
    variant = " / ".join(x for x in [order.color, order.size] if x)
    variant_text = f" ({variant})" if variant else ""
    name = f"@{order.username}" if order.username else (order.full_name or "کاربر ناشناس")
    created = order.created_at.strftime("%Y-%m-%d %H:%M") if order.created_at else "-"
    return f"🧾 سفارش\n📦 {product_title}{variant_text}\n👤 {name}\n🕒 {created}"


def _order_ref(order) -> str:
    """معرفیِ یک سفارش بدون آیدی عددی - برای گزارش‌های ادمین (مثل لیست سفارش‌های ردشده)."""
    name = f"@{order.username}" if order.username else (order.full_name or "کاربر ناشناس")
    variant = " / ".join(x for x in [order.color, order.size] if x)
    return f"{name} ({variant})" if variant else name


def _actions_keyboard(order_id: int, *, can_edit: bool) -> InlineKeyboardMarkup:
    row = [InlineKeyboardButton(text="❌ لغو سفارش", callback_data=f"admin_cancel_order:{order_id}")]
    if can_edit:
        row.insert(0, InlineKeyboardButton(text="✏️ ویرایش", callback_data=f"admin_edit_order:{order_id}"))
    return InlineKeyboardMarkup(inline_keyboard=[row])


def _edit_variants_keyboard(
    order_id: int,
    colors: list[str],
    sizes: list[str],
) -> InlineKeyboardMarkup:
    """کیبورد انتخاب رنگ/سایز جدید — مشابه دکمه‌های سفارش مشتری."""
    keyboard = []

    if colors and sizes:
        for ci, color in enumerate(colors):
            row = []
            for si, size in enumerate(sizes):
                row.append(
                    InlineKeyboardButton(
                        text=f"{color} / {size}",
                        callback_data=f"admin_edit_combo:{order_id}:{ci}:{si}",
                    )
                )
            keyboard.append(row)
    elif colors:
        row = []
        for ci, color in enumerate(colors):
            row.append(
                InlineKeyboardButton(
                    text=f"🎨 {color}",
                    callback_data=f"admin_edit_combo:{order_id}:{ci}:-",
                )
            )
        keyboard.append(row)
    elif sizes:
        row = []
        for si, size in enumerate(sizes):
            row.append(
                InlineKeyboardButton(
                    text=f"📏 {size}",
                    callback_data=f"admin_edit_combo:{order_id}:-:{si}",
                )
            )
        keyboard.append(row)

    keyboard.append(
        [InlineKeyboardButton(text="↩️ انصراف", callback_data=f"admin_edit_back:{order_id}")]
    )
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def _product_has_variants(product) -> bool:
    if product is None:
        return False
    return bool(product_service.get_colors(product) or product_service.get_sizes(product))


@router.message(F.text == "🧾 سفارش‌ها")
async def list_recent_orders(message: Message):
    orders = await order_service.get_recent_active_orders(limit=20)
    if not orders:
        await message.answer("سفارش فعالی ثبت نشده است.")
        return

    await message.answer(
        f"🧾 {len(orders)} سفارش فعال اخیر (فقط ادمین‌ها می‌تونن ویرایش یا لغو کنن):"
    )
    for o in orders:
        product = await product_service.get_product(o.product_id)
        title = product.title if product else "(محصول حذف‌شده)"
        await message.answer(
            _order_text(o, title),
            reply_markup=_actions_keyboard(o.id, can_edit=_product_has_variants(product)),
        )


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

    note = "\n\n❌ لغو شد توسط ادمین."
    alert = None
    if order.stage >= order_service.STAGE_INVOICE_SENT:
        # فاکتورِ مشتری با مبلغِ قبلی سرِ جاشه؛ باید دستی اصلاح/هماهنگ بشه
        note += "\n⚠️ این سفارش قبلاً فاکتور شده بود؛ مبلغِ فاکتورِ ارسال‌شده برای مشتری اصلاح نشد."
        if order.payment_mark == "verified":
            note += "\n⚠️ رسیدِ این سفارش تایید شده بود (پرداخت‌شده) — در صورت نیاز استرداد رو دستی هماهنگ کن."
        alert = "سفارش لغو شد، ولی فاکتورِ ارسال‌شده‌ی مشتری اصلاح نشد (توضیح زیر پیام)."
    await callback.message.edit_text(callback.message.text + note)
    await callback.answer(alert or "سفارش لغو شد ✅", show_alert=bool(alert))


@router.callback_query(F.data.startswith("admin_edit_order:"))
async def edit_order_start(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])
    order = await order_service.get_order(order_id)
    if order is None or order.status == "cancelled":
        await callback.answer("این سفارش پیدا نشد یا لغو شده.", show_alert=True)
        return

    product = await product_service.get_product(order.product_id)
    if product is None:
        await callback.answer("محصول این سفارش پیدا نشد.", show_alert=True)
        return

    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    if not colors and not sizes:
        await callback.answer("این محصول رنگ/سایزی برای ویرایش ندارد.", show_alert=True)
        return

    title = product.title
    await callback.message.edit_text(
        _order_text(order, title) + "\n\n✏️ گزینهٔ جدید را انتخاب کنید:",
        reply_markup=_edit_variants_keyboard(order_id, colors, sizes),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_edit_back:"))
async def edit_order_back(callback: CallbackQuery):
    order_id = int(callback.data.split(":")[1])
    order = await order_service.get_order(order_id)
    if order is None:
        await callback.answer("این سفارش پیدا نشد.", show_alert=True)
        return

    product = await product_service.get_product(order.product_id)
    title = product.title if product else "(محصول حذف‌شده)"
    text = _order_text(order, title)
    if order.status == "cancelled":
        text += "\n\n❌ لغو شد توسط ادمین."
        await callback.message.edit_text(text)
    else:
        await callback.message.edit_text(
            text,
            reply_markup=_actions_keyboard(order.id, can_edit=_product_has_variants(product)),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("admin_edit_combo:"))
async def edit_order_apply(callback: CallbackQuery):
    _, _, order_id, color_idx, size_idx = callback.data.split(":")
    order_id = int(order_id)

    order = await order_service.get_order(order_id)
    if order is None or order.status == "cancelled":
        await callback.answer("این سفارش پیدا نشد یا لغو شده.", show_alert=True)
        return

    product = await product_service.get_product(order.product_id)
    if product is None:
        await callback.answer("محصول این سفارش پیدا نشد.", show_alert=True)
        return

    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    color = colors[int(color_idx)] if color_idx != "-" else None
    size = sizes[int(size_idx)] if size_idx != "-" else None

    updated, status = await order_service.update_order(order_id, color=color, size=size)

    if status == "not_found":
        await callback.answer("این سفارش پیدا نشد یا لغو شده.", show_alert=True)
        return
    if status == "duplicate":
        await callback.answer(
            "⚠️ همین کاربر قبلاً همین ترکیب رنگ/سایز را سفارش داده.",
            show_alert=True,
        )
        return
    if status == "unchanged":
        await callback.answer("تغییری اعمال نشد (همان گزینه قبلی).", show_alert=True)
        return

    from handlers.orders import refresh_product_message

    await refresh_product_message(callback.bot, updated.product_id)

    variant = " / ".join(x for x in [updated.color, updated.size] if x)
    variant_text = f" ({variant})" if variant else ""

    try:
        await callback.bot.send_message(
            updated.user_id,
            f"سفارش شما توسط ادمین ویرایش شد{variant_text} ✅",
        )
    except Exception:
        pass

    await callback.message.edit_text(
        _order_text(updated, product.title) + "\n\n✏️ ویرایش شد توسط ادمین.",
        reply_markup=_actions_keyboard(updated.id, can_edit=True),
    )
    await callback.answer("سفارش ویرایش شد ✅")


# ==================== تایید سفارش‌ها و صدور فاکتور (لیست محصول -> لیست یوزرنیم) ====================

def _product_pick_keyboard(products_with_counts: list[tuple]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=f"📦 {p.title} ({count} سفارش در انتظار)",
                callback_data=f"pconf_pick_product:{p.id}",
            )
        ]
        for p, count in products_with_counts
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _render_pending(product, orders: list, selected: set[int]) -> tuple[str, InlineKeyboardMarkup]:
    rows: list[list[InlineKeyboardButton]] = []
    for o in orders:
        name = f"@{o.username}" if o.username else (o.full_name or "کاربر ناشناس")
        variant = " / ".join(x for x in [o.color, o.size] if x)
        variant_text = f" ({variant})" if variant else ""
        mark = "✅" if o.id in selected else "⬜"
        rows.append(
            [
                InlineKeyboardButton(
                    text=f"{mark} {name}{variant_text}",
                    callback_data=f"pconf_toggle:{o.id}",
                )
            ]
        )

    rows.append(
        [InlineKeyboardButton(text=f"✅ تایید انتخاب‌شده‌ها ({len(selected)})", callback_data="pconf_go")]
    )
    rows.append(
        [InlineKeyboardButton(text=f"❌ رد کردن انتخاب‌شده‌ها ({len(selected)})", callback_data="pconf_reject")]
    )
    rows.append([InlineKeyboardButton(text="🔙 برگشت به لیست محصولات", callback_data="pconf_back")])

    text = (
        f"📦 <b>{product.title}</b>\n"
        f"🧾 {len(orders)} سفارش در انتظار تایید.\n"
        "روی هر سفارش بزن تا انتخاب/لغوِ انتخاب بشه.\n\n"
        "✅ تایید = فاکتور صادر میشه | ❌ رد کردن = سفارش کاملاً حذف میشه"
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text == "💳 تایید و صدور فاکتور")
async def list_pending_products(message: Message, state: FSMContext):
    products_with_counts = await order_service.get_pending_products()
    if not products_with_counts:
        await message.answer("محصولی با سفارش در-انتظار تایید وجود نداره.")
        return

    await state.clear()
    await state.set_state(ConfirmOrders.pick_product)
    await message.answer(
        "برای کدوم محصول می‌خوای وضعیتِ سفارش‌ها رو مشخص کنی؟",
        reply_markup=_product_pick_keyboard(products_with_counts),
    )


@router.callback_query(ConfirmOrders.pick_product, F.data.startswith("pconf_pick_product:"))
async def pick_product_for_confirm(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    product = await product_service.get_product(product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return

    orders = await order_service.get_pending_orders_for_product(product_id)
    if not orders:
        await callback.answer("دیگه سفارش در-انتظاری برای این محصول نیست.", show_alert=True)
        return

    await state.set_state(ConfirmOrders.selecting)
    await state.update_data(product_id=product_id, selected=[])
    text, keyboard = await _render_pending(product, orders, set())
    await callback.message.edit_text(text, reply_markup=keyboard)
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data == "pconf_back")
async def back_to_product_list(callback: CallbackQuery, state: FSMContext):
    products_with_counts = await order_service.get_pending_products()
    if not products_with_counts:
        await state.clear()
        await callback.message.edit_text("محصولی با سفارش در-انتظار تایید وجود نداره.")
        await callback.answer()
        return

    await state.set_state(ConfirmOrders.pick_product)
    await callback.message.edit_text(
        "برای کدوم محصول می‌خوای وضعیتِ سفارش‌ها رو مشخص کنی؟",
        reply_markup=_product_pick_keyboard(products_with_counts),
    )
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data.startswith("pconf_toggle:"))
async def toggle_pending_order(callback: CallbackQuery, state: FSMContext):
    order_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    selected = set(data.get("selected", []))
    selected.symmetric_difference_update({order_id})
    await state.update_data(selected=list(selected))

    product = await product_service.get_product(data["product_id"])
    orders = await order_service.get_pending_orders_for_product(data["product_id"])
    text, keyboard = await _render_pending(product, orders, selected)
    try:
        await callback.message.edit_text(text, reply_markup=keyboard)
    except Exception:
        # اگه متن تغییری نکرده باشه، تلگرام خطای "message is not modified" میده - بی‌خطره
        pass
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data == "pconf_reject")
async def reject_pending_selection(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    selected = list(set(data.get("selected", [])))
    if not selected:
        await callback.answer("هیچ سفارشی انتخاب نشده.", show_alert=True)
        return

    deleted_count = await order_service.delete_orders(selected)
    await state.clear()
    await callback.message.edit_text(f"❌ {deleted_count} سفارش کاملاً حذف شد.")
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data == "pconf_go")
async def confirm_pending_selection(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    selected = list(set(data.get("selected", [])))
    if not selected:
        await callback.answer("هیچ سفارشی انتخاب نشده.", show_alert=True)
        return

    product = await product_service.get_product(data["product_id"])
    await callback.answer()

    if product and product.currency != "تومان":
        from services import rate_service

        rate = await rate_service.get_rate(product.currency)
        if rate:
            await callback.message.edit_text(
                f"⏳ در حال صدور فاکتور... (نرخ استفاده‌شده: هر {product.currency} = {rate:,.0f} تومان)"
            )
        else:
            await callback.message.edit_text(
                f"⚠️ برای «{product.currency}» هیچ نرخی ثبت نشده! اول از «💱 نرخ ارز» ثبتش کن، "
                "بعد دوباره از «🧾 فاکتورهای پرداخت‌نشده» امتحان کن."
            )

    await _finalize_confirm(callback.message, state, selected, rate_override=None)


async def _finalize_confirm(message: Message, state: FSMContext, selected: list[int], rate_override: float | None):
    result = await order_service.confirm_orders_and_invoice(selected, message.bot, rate_override=rate_override)
    await state.clear()

    lines = []
    if result["invoiced"]:
        lines.append(f"✅ فاکتور برای {len(result['invoiced'])} سفارش با موفقیت ارسال شد.")
    if result["skipped_no_card"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_card"])
        lines.append(
            f"⚠️ {len(result['skipped_no_card'])} سفارش رد شد چون محصولشون هنوز کارتی نداره: {ids}\n"
            "از «ویرایش محصول» یک کارت براشون تنظیم کن و دوباره امتحان کن."
        )
    if result["skipped_no_rate"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_rate"])
        lines.append(
            f"⚠️ {len(result['skipped_no_rate'])} سفارش رد شد چون نرخ ارزِ واحد پولشون هنوز ثبت نشده: {ids}\n"
            "از «💱 نرخ ارز» اول نرخ رو ثبت کن و دوباره امتحان کن."
        )
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(
            f"⚠️ ارسال فاکتور به پیویِ {total_failed} سفارش شکست خورد "
            "(احتمالاً کاربر هنوز /start نزده)."
        )
    if not lines:
        lines.append("هیچ تغییری اعمال نشد.")

    await message.answer("\n\n".join(lines))


@router.message(F.text == "/cancel", ConfirmOrders.selecting)
async def cancel_confirm_selecting(message: Message, state: FSMContext):
    await state.clear()
    await message.answer("لغو شد ❌")


# ==================== ارسال فاکتور (محصول موجود یا کالای متفرقه، با ارز و نرخ) ====================

@router.message(F.text == "📦 فاکتور برای محصول")
async def send_invoice_start(message: Message, state: FSMContext):
    from services import rate_service

    rates = await rate_service.get_all_rates()
    await message.answer(
        "⚠️ یادت نره! قبل از صدور فاکتور، نرخ ارزها رو چک کن:\n\n"
        + rate_service.format_rates_message(rates)
    )

    await state.clear()
    await state.set_state(SendInvoice.photo)
    await message.answer(
        "یک عکس برای این محصول بفرست.\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )


@router.message(SendInvoice.photo, F.photo)
async def send_invoice_photo(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id
    await state.update_data(image=file_id)
    await state.set_state(SendInvoice.title)
    await message.answer("عنوان محصول رو بفرست:")


@router.message(SendInvoice.photo)
async def send_invoice_photo_invalid(message: Message):
    await message.answer("لطفاً یک عکس بفرست.")


@router.message(SendInvoice.title)
async def send_invoice_title(message: Message, state: FSMContext):
    title = (message.text or "").strip()
    if not title:
        await message.answer("لطفاً عنوان رو به‌صورت متن بفرست.")
        return
    await state.update_data(title=title)
    await state.set_state(SendInvoice.currency)

    from keyboards.products import CURRENCIES

    rows = [[InlineKeyboardButton(text=c, callback_data=f"send_invoice_currency:{c}")] for c in CURRENCIES]
    rows.append(
        [InlineKeyboardButton(text="تومان (بدون نیاز به نرخ ارز)", callback_data="send_invoice_currency:تومان")]
    )
    await message.answer(
        "واحد ارزیِ قیمتِ این کالا رو انتخاب کن:",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
    )


@router.callback_query(SendInvoice.currency, F.data.startswith("send_invoice_currency:"))
async def send_invoice_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data.split(":", 1)[1]
    await state.update_data(currency=currency)
    await state.set_state(SendInvoice.price)

    text = f"✅ واحد ارزی: {currency}"
    if currency != "تومان":
        from services import rate_service

        rate = await rate_service.get_rate(currency)
        if rate:
            text += f"\nنرخ فعلی: هر {currency} = {rate:,.0f} تومان"
        else:
            text += (
                f"\n⚠️ برای «{currency}» هیچ نرخی ثبت نشده! اول از «💱 نرخ ارز» یه نرخ "
                "براش ثبت کن، وگرنه این فاکتور موقع صدور رد میشه."
            )

    await callback.message.edit_text(text)
    await callback.message.answer(f"قیمتِ کالا رو به {currency} بفرست (فقط عدد):")
    await callback.answer()


@router.message(SendInvoice.price)
async def send_invoice_price(message: Message, state: FSMContext):
    price = parse_amount(message.text)
    if price is None:
        await message.answer("مبلغ نامعتبره. فقط یک عدد مثبت بفرست، مثلاً: 500000")
        return

    await state.update_data(price=price)
    await _ask_send_invoice_card(message, state)


async def _ask_send_invoice_card(message: Message, state: FSMContext):
    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await message.answer(
            "هیچ کارت فعالی وجود نداره. اول از «➕ افزودن کارت» یکی بساز، بعد دوباره امتحان کن."
        )
        await state.clear()
        return

    await state.set_state(SendInvoice.card)
    await message.answer(
        "واریزی این کالا به کدوم کارت انجام بشه؟",
        reply_markup=card_select_keyboard(cards, callback_prefix="send_invoice_card"),
    )


@router.callback_query(SendInvoice.card, F.data.startswith("send_invoice_card:"))
async def send_invoice_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    await state.update_data(card_id=card_id)
    await state.set_state(SendInvoice.usernames)
    await callback.message.edit_text("✅ کارت انتخاب شد.")
    await callback.message.answer(
        "حالا یوزرنیمِ افرادی که می‌خوای براشون فاکتور بفرستی رو بفرست؛ هر کدوم تو یک خط جدا "
        "(با @ یا بدون @ فرقی نداره)."
    )
    await callback.answer()


@router.message(SendInvoice.usernames)
async def send_invoice_usernames(message: Message, state: FSMContext):
    raw_lines = [line.strip().lstrip("@") for line in (message.text or "").splitlines()]
    usernames = [u for u in raw_lines if u]
    if not usernames:
        await message.answer("هیچ یوزرنیمی پیدا نکردم. دوباره بفرست، هر کدوم تو یک خط جدا.")
        return

    data = await state.get_data()
    await state.clear()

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

    if not resolved:
        msg = (
            "هیچ‌کدوم از این یوزرنیم‌ها تو کاربرای شناخته‌شده‌ی بات پیدا نشدن "
            "(یعنی هنوز /start نزدن یا یوزرنیمشون اشتباهه)."
        )
        if admin_blocked:
            msg += "\n⛔ این‌ها هم حساب ادمین هستن و فاکتور نمی‌گیرن: " + ", ".join(f"@{u}" for u in admin_blocked)
        await message.answer(msg)
        return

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

    order_ids = []
    for username, user_id, full_name in resolved:
        order, order_status = await order_service.create_order(
            product_id=product.id,
            user_id=user_id,
            username=username,
            full_name=full_name,
        )
        if order is not None:
            order_ids.append(order.id)

    rate_override = None  # همیشه از نرخ ذخیره‌شده‌ی فعلی استفاده میشه، نه ورودی دستی
    result = await order_service.confirm_orders_and_invoice(order_ids, message.bot, rate_override=rate_override)
    leftover = await _cleanup_unissued(order_ids, result)

    lines = []
    if result["invoiced"]:
        lines.append(f"✅ فاکتور برای {len(result['invoiced'])} نفر ارسال شد.")
    if result["skipped_no_rate"]:
        lines.append(
            f"⚠️ {len(result['skipped_no_rate'])} سفارش رد شد چون نرخِ ارزِ «{data['currency']}» ثبت نشده. "
            "اول از «💱 نرخ ارز» نرخ رو ثبت کن و فاکتور رو دوباره بساز."
        )
    if result["skipped_no_card"]:
        lines.append(f"⚠️ {len(result['skipped_no_card'])} سفارش بدون کارتِ مشخص‌شده رد شدن.")
    if not_found:
        lines.append(
            f"⚠️ {len(not_found)} یوزرنیم پیدا نشد (احتمالاً /start نزدن): "
            + ", ".join(f"@{u}" for u in not_found)
        )
    if admin_blocked:
        lines.append(
            f"⛔ {len(admin_blocked)} یوزرنیم حساب ادمین بودن و فاکتور نگرفتن: "
            + ", ".join(f"@{u}" for u in admin_blocked)
        )
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(f"⚠️ ارسال فاکتور به پیویِ {total_failed} نفر شکست خورد.")

    await message.answer("\n\n".join(lines) if lines else "هیچ فاکتوری ارسال نشد.")




# ==================== ارسال باربری ====================

@router.message(F.text == "🚛 ارسال باربری")
async def freight_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(FreightInvoice.photo)
    await message.answer(
        "عکس ترازو (وزن بار) رو بفرست.\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )


@router.message(FreightInvoice.photo, F.photo)
async def freight_photo(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id
    await state.update_data(image=file_id)
    await state.set_state(FreightInvoice.price)
    await message.answer("مبلغ باربری رو به تومان بفرست (فقط عدد):")


@router.message(FreightInvoice.photo)
async def freight_photo_invalid(message: Message):
    await message.answer("لطفاً یک عکس بفرست.")


@router.message(FreightInvoice.price)
async def freight_price(message: Message, state: FSMContext):
    price = parse_amount(message.text)
    if price is None:
        await message.answer("مبلغ نامعتبره. فقط یک عدد مثبت بفرست، مثلاً: 500000")
        return

    await state.update_data(price=price)
    await _freight_ask_card(message, state)


async def _freight_ask_card(message: Message, state: FSMContext) -> None:
    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await message.answer(
            "هیچ کارت فعالی وجود نداره. اول از «➕ افزودن کارت» یکی بساز، بعد دوباره امتحان کن."
        )
        await state.clear()
        return

    await state.set_state(FreightInvoice.card)
    await message.answer(
        "واریزی این باربری به کدوم کارت انجام بشه؟",
        reply_markup=card_select_keyboard(cards, callback_prefix="freight_card"),
    )


@router.callback_query(FreightInvoice.card, F.data.startswith("freight_card:"))
async def freight_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    await state.update_data(card_id=card_id)
    await state.set_state(FreightInvoice.username)
    await callback.message.edit_text("✅ کارت انتخاب شد.")
    await callback.message.answer(
        "یوزرنیمِ کاربرها رو بفرست؛ هر کدوم تو یک خط جدا (با @ یا بدون @ فرقی نداره).\n"
        "این عکس و مبلغ باربری برای همه‌شون ارسال میشه."
    )
    await callback.answer()


@router.message(FreightInvoice.username)
async def freight_username(message: Message, state: FSMContext):
    raw_lines = [line.strip().lstrip("@") for line in (message.text or "").splitlines()]
    usernames = list(dict.fromkeys(u for u in raw_lines if u))
    if not usernames:
        await message.answer("هیچ یوزرنیمی پیدا نکردم. دوباره بفرست، هر کدوم تو یک خط جدا.")
        return

    data = await state.get_data()
    await state.clear()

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

    if not resolved:
        msg = (
            "هیچ‌کدوم از این یوزرنیم‌ها تو کاربرای شناخته‌شده‌ی بات پیدا نشدن "
            "(یعنی هنوز /start نزدن یا یوزرنیمشون اشتباهه)."
        )
        if not_found:
            msg += "\n⚠️ پیدا نشدن: " + ", ".join(f"@{u}" for u in not_found)
        if admin_blocked:
            msg += "\n⛔ حساب ادمین هستن و فاکتور نمی‌گیرن: " + ", ".join(f"@{u}" for u in admin_blocked)
        await message.answer(msg)
        return

    product = await product_service.create_product(
        title=order_service.FREIGHT_PRODUCT_TITLE,
        description=None,
        price=data["price"],
        currency="تومان",
        max_orders=None,
        images=[data["image"]],
        card_id=data["card_id"],
        is_misc=True,
        is_freight=True,
    )

    order_ids = []
    for username, user_id, full_name in resolved:
        order, _ = await order_service.create_order(
            product_id=product.id,
            user_id=user_id,
            username=username,
            full_name=full_name,
        )
        if order is not None:
            order_ids.append(order.id)

    if not order_ids:
        await message.answer("⚠️ مشکلی تو ثبت پیش اومد، دوباره امتحان کن.")
        return

    result = await order_service.confirm_orders_and_invoice(order_ids, message.bot)
    await _cleanup_unissued(order_ids, result)

    lines = []
    if result["invoiced"]:
        lines.append(f"✅ فاکتور باربری برای {len(result['invoiced'])} نفر ارسال شد.")
    if not_found:
        lines.append(
            f"⚠️ {len(not_found)} یوزرنیم پیدا نشد (احتمالاً /start نزدن؛ رد شدن): "
            + ", ".join(f"@{u}" for u in not_found)
        )
    if admin_blocked:
        lines.append(
            f"⛔ {len(admin_blocked)} یوزرنیم حساب ادمین بودن و فاکتور نگرفتن: "
            + ", ".join(f"@{u}" for u in admin_blocked)
        )
    if result["skipped_no_card"]:
        lines.append(f"⚠️ {len(result['skipped_no_card'])} سفارش بدون کارتِ مشخص‌شده رد شدن.")
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(f"⚠️ ارسال فاکتور به پیویِ {total_failed} نفر شکست خورد.")

    await message.answer("\n\n".join(lines) or "هیچ تغییری اعمال نشد.")
