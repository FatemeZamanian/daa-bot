from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import order_service, product_service

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class ConfirmOrders(StatesGroup):
    selecting = State()


class InvoiceByUsername(StatesGroup):
    pick_product = State()
    usernames = State()


class MiscInvoice(StatesGroup):
    photo = State()
    title = State()
    price = State()
    card = State()
    usernames = State()


class FreightInvoice(StatesGroup):
    photo = State()
    price = State()
    card = State()
    username = State()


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

    await callback.message.edit_text(callback.message.text + "\n\n❌ لغو شد توسط ادمین.")
    await callback.answer("سفارش لغو شد ✅")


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


# ==================== تایید چندتایی سفارش‌ها و صدور فاکتور ====================

async def _render_pending(orders: list, selected: set[int]) -> tuple[str, InlineKeyboardMarkup]:
    by_product: dict[int, list] = {}
    for o in orders:
        by_product.setdefault(o.product_id, []).append(o)

    rows: list[list[InlineKeyboardButton]] = []
    for product_id, prod_orders in by_product.items():
        product = await product_service.get_product(product_id)
        title = product.title if product else "(محصول حذف‌شده)"
        rows.append([InlineKeyboardButton(text=f"📦 {title}", callback_data="noop")])
        for o in prod_orders:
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
    rows.append([InlineKeyboardButton(text="↩️ انصراف", callback_data="pconf_cancel")])

    text = (
        f"🧾 {len(orders)} سفارش در انتظار تایید (فقط محصولاتی که مهلت/ظرفیتشون تموم شده).\n"
        "روی هر سفارش بزن تا انتخاب/لغوِ انتخاب بشه.\n\n"
        "✅ تایید = فاکتور صادر میشه | ❌ رد کردن = سفارش کاملاً حذف میشه\n\n"
        "توجه: سفارش‌های یک کاربر که به یک کارت مربوطن، یکجا و با مبلغ جمع‌شده فاکتور می‌شن."
    )
    return text, InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(F.text == "💳 تایید و صدور فاکتور")
async def list_pending_orders(message: Message, state: FSMContext):
    orders = await order_service.get_pending_orders()
    if not orders:
        await message.answer("سفارش پرداخت‌نشده‌ای برای تایید وجود نداره.")
        return

    await state.set_state(ConfirmOrders.selecting)
    await state.update_data(selected=[])
    text, keyboard = await _render_pending(orders, set())
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(ConfirmOrders.selecting, F.data == "noop")
async def noop_callback(callback: CallbackQuery):
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data.startswith("pconf_toggle:"))
async def toggle_pending_order(callback: CallbackQuery, state: FSMContext):
    order_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    selected = set(data.get("selected", []))
    selected.symmetric_difference_update({order_id})
    await state.update_data(selected=list(selected))

    orders = await order_service.get_pending_orders()
    text, keyboard = await _render_pending(orders, selected)
    try:
        await callback.message.edit_text(text, reply_markup=keyboard)
    except Exception:
        # اگه متن تغییری نکرده باشه، تلگرام خطای "message is not modified" میده - بی‌خطره
        pass
    await callback.answer()


@router.callback_query(ConfirmOrders.selecting, F.data == "pconf_cancel")
async def cancel_pending_selection(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text("لغو شد ❌")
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

    result = await order_service.confirm_orders_and_invoice(selected, callback.bot)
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
    if result["skipped_no_profile"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_profile"])
        lines.append(
            f"⚠️ {len(result['skipped_no_profile'])} سفارش رد شد چون کاربرشون هنوز اطلاعاتشو کامل نکرده: {ids}\n"
            "براشون یادآوری فرستاده شد؛ بعد از اینکه کامل کردن، دوباره از همینجا تایید کن."
        )
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(
            f"⚠️ ارسال فاکتور به پیویِ {total_failed} سفارش شکست خورد "
            "(احتمالاً کاربر هنوز /start نزده)."
        )
    if not lines:
        lines.append("هیچ تغییری اعمال نشد.")

    await callback.message.edit_text("\n\n".join(lines))
    await callback.answer()


# ==================== ارسال فاکتور با لیست یوزرنیم ====================

@router.message(F.text == "🧾 ارسال فاکتور با یوزرنیم")
async def invoice_by_username_start(message: Message, state: FSMContext):
    from keyboards.products import edit_products_keyboard

    products = await product_service.get_all_products()
    if not products:
        await message.answer("هنوز هیچ محصولی ثبت نشده است.")
        return

    await state.clear()
    await state.set_state(InvoiceByUsername.pick_product)
    await message.answer(
        "برای کدوم محصول می‌خوای فاکتور بفرستی؟\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)",
        reply_markup=edit_products_keyboard(products, callback_prefix="invoice_product"),
    )


@router.callback_query(InvoiceByUsername.pick_product, F.data.startswith("invoice_product:"))
async def invoice_by_username_pick_product(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    product = await product_service.get_product(product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return

    await state.update_data(product_id=product_id)
    await state.set_state(InvoiceByUsername.usernames)
    await callback.message.edit_text(f"📦 محصول انتخاب‌شده: {product.title}")
    await callback.message.answer(
        "حالا یوزرنیم افرادی که می‌خوای براشون فاکتور بفرستی رو بفرست؛ هر کدوم تو یک خط جدا "
        "(با @ یا بدون @ فرقی نداره). مثال:\n\nali_shop\n@sara_1234\nreza99"
    )
    await callback.answer()


@router.message(InvoiceByUsername.usernames)
async def invoice_by_username_send(message: Message, state: FSMContext):
    data = await state.get_data()
    product_id = data["product_id"]

    raw_lines = [line.strip().lstrip("@") for line in message.text.splitlines()]
    usernames = [u for u in raw_lines if u]
    if not usernames:
        await message.answer("هیچ یوزرنیمی پیدا نکردم. دوباره بفرست، هر کدوم تو یک خط جدا.")
        return

    wanted = {u.lower() for u in usernames}

    pending = await order_service.get_pending_orders()
    matched_order_ids = []
    matched_usernames = set()
    for o in pending:
        if o.product_id != product_id:
            continue
        if o.username and o.username.lower() in wanted:
            matched_order_ids.append(o.id)
            matched_usernames.add(o.username.lower())

    not_found = [u for u in usernames if u.lower() not in matched_usernames]

    await state.clear()

    if not matched_order_ids:
        await message.answer(
            "هیچ سفارشِ در-انتظاری برای این محصول با این یوزرنیم‌ها پیدا نشد.\n"
            "(شاید قبلاً تایید شده باشن، یا یوزرنیم اشتباه باشه.)"
        )
        return

    result = await order_service.confirm_orders_and_invoice(matched_order_ids, message.bot)

    lines = []
    if result["invoiced"]:
        lines.append(f"✅ فاکتور برای {len(result['invoiced'])} سفارش ارسال شد.")
    if not_found:
        lines.append(
            f"⚠️ {len(not_found)} یوزرنیم سفارشِ در-انتظاری برای این محصول نداشتن: "
            + ", ".join(f"@{u}" for u in not_found)
        )
    if result["skipped_no_card"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_card"])
        lines.append(f"⚠️ این محصول هنوز کارتی نداره، سفارش‌های {ids} رد شدن.")
    if result["skipped_no_profile"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_profile"])
        lines.append(f"⚠️ کاربر این سفارش‌ها هنوز اطلاعاتشو کامل نکرده، رد شدن: {ids}")
    if result["skipped_no_rate"]:
        ids = ", ".join(_order_ref(o) for o in result["skipped_no_rate"])
        lines.append(f"⚠️ نرخ ارزِ این محصول ثبت نشده، سفارش‌های {ids} رد شدن.")
    if result["failed_dm"]:
        total_failed = sum(len(orders) for _, orders in result["failed_dm"])
        lines.append(f"⚠️ ارسال فاکتور به پیویِ {total_failed} سفارش شکست خورد.")

    await message.answer("\n\n".join(lines))


# ==================== فاکتور کالای متفرقه (بدون محصول در کاتالوگ) ====================

@router.message(F.text == "🧾 فاکتور کالای متفرقه")
async def misc_invoice_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(MiscInvoice.photo)
    await message.answer(
        "یک عکس برای این کالای متفرقه بفرست.\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )


@router.message(MiscInvoice.photo, F.photo)
async def misc_invoice_photo(message: Message, state: FSMContext):
    file_id = message.photo[-1].file_id
    await state.update_data(image=file_id)
    await state.set_state(MiscInvoice.title)
    await message.answer("عنوان کالا رو بفرست:")


@router.message(MiscInvoice.photo)
async def misc_invoice_photo_invalid(message: Message):
    await message.answer("لطفاً یک عکس بفرست.")


@router.message(MiscInvoice.title)
async def misc_invoice_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text.strip())
    await state.set_state(MiscInvoice.price)
    await message.answer("مبلغ نهایی به تومان رو بفرست (فقط عدد، بدون کاما یا حروف):")


@router.message(MiscInvoice.price)
async def misc_invoice_price(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", "")
    try:
        price = float(text)
    except ValueError:
        await message.answer("مبلغ نامعتبره. فقط عدد بفرست، مثلاً: 500000")
        return

    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await message.answer(
            "هیچ کارت فعالی وجود نداره. اول از «➕ افزودن کارت» یکی بساز، بعد دوباره امتحان کن."
        )
        await state.clear()
        return

    await state.update_data(price=price)
    await state.set_state(MiscInvoice.card)
    await message.answer(
        "واریزی این کالا به کدوم کارت انجام بشه؟",
        reply_markup=card_select_keyboard(cards, callback_prefix="misc_invoice_card"),
    )


@router.callback_query(MiscInvoice.card, F.data.startswith("misc_invoice_card:"))
async def misc_invoice_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    await state.update_data(card_id=card_id)
    await state.set_state(MiscInvoice.usernames)
    await callback.message.edit_text("✅ کارت انتخاب شد.")
    await callback.message.answer(
        "حالا یوزرنیمِ افرادی که می‌خوای براشون فاکتور بفرستی رو بفرست؛ هر کدوم تو یک خط جدا "
        "(با @ یا بدون @ فرقی نداره)."
    )
    await callback.answer()


@router.message(MiscInvoice.usernames)
async def misc_invoice_usernames(message: Message, state: FSMContext):
    raw_lines = [line.strip().lstrip("@") for line in message.text.splitlines()]
    usernames = [u for u in raw_lines if u]
    if not usernames:
        await message.answer("هیچ یوزرنیمی پیدا نکردم. دوباره بفرست، هر کدوم تو یک خط جدا.")
        return

    data = await state.get_data()
    await state.clear()

    from services import user_service

    resolved: list[tuple[str, int, str | None]] = []  # (username, user_id, full_name)
    not_found = []
    for u in usernames:
        bot_user = await user_service.find_by_username(u)
        if bot_user is None:
            not_found.append(u)
        else:
            resolved.append((bot_user.username or u, bot_user.user_id, bot_user.full_name))

    if not resolved:
        await message.answer(
            "هیچ‌کدوم از این یوزرنیم‌ها تو کاربرای شناخته‌شده‌ی بات پیدا نشدن "
            "(یعنی هنوز /start نزدن یا یوزرنیمشون اشتباهه)."
        )
        return

    product = await product_service.create_product(
        title=data["title"],
        description=None,
        price=data["price"],
        currency="تومان",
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

    result = await order_service.confirm_orders_and_invoice(order_ids, message.bot)

    lines = []
    if result["invoiced"]:
        lines.append(f"✅ فاکتور برای {len(result['invoiced'])} نفر ارسال شد.")
    if not_found:
        lines.append(
            f"⚠️ {len(not_found)} یوزرنیم پیدا نشد (احتمالاً /start نزدن): "
            + ", ".join(f"@{u}" for u in not_found)
        )
    if result["skipped_no_profile"]:
        lines.append(
            f"⚠️ {len(result['skipped_no_profile'])} نفر هنوز اطلاعاتشونو کامل نکردن، "
            "فاکتور براشون نرفت (یادآوری براشون فرستاده شد)."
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
    text = message.text.strip().replace(",", "")
    try:
        price = float(text)
    except ValueError:
        await message.answer("مبلغ نامعتبره. فقط عدد بفرست، مثلاً: 500000")
        return

    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await message.answer(
            "هیچ کارت فعالی وجود نداره. اول از «➕ افزودن کارت» یکی بساز، بعد دوباره امتحان کن."
        )
        await state.clear()
        return

    await state.update_data(price=price)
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
    await callback.message.answer("یوزرنیمِ کاربر رو بفرست (با @ یا بدون @):")
    await callback.answer()


@router.message(FreightInvoice.username)
async def freight_username(message: Message, state: FSMContext):
    username = message.text.strip().lstrip("@")
    if not username:
        await message.answer("یوزرنیم نامعتبره. دوباره بفرست.")
        return

    data = await state.get_data()
    await state.clear()

    from services import user_service

    bot_user = await user_service.find_by_username(username)
    if bot_user is None:
        await message.answer(
            f"⚠️ یوزرنیم @{username} تو کاربرای شناخته‌شده‌ی بات پیدا نشد "
            "(یعنی هنوز /start نزده یا یوزرنیم اشتباهه)."
        )
        return

    product = await product_service.create_product(
        title="🚛 هزینه باربری",
        description=None,
        price=data["price"],
        currency="تومان",
        max_orders=None,
        images=[data["image"]],
        card_id=data["card_id"],
        is_misc=True,
    )

    order, order_status = await order_service.create_order(
        product_id=product.id,
        user_id=bot_user.user_id,
        username=bot_user.username or username,
        full_name=bot_user.full_name,
    )
    if order is None:
        await message.answer("⚠️ مشکلی تو ثبت پیش اومد، دوباره امتحان کن.")
        return

    result = await order_service.confirm_orders_and_invoice([order.id], message.bot)

    if result["invoiced"]:
        await message.answer(f"✅ فاکتور باربری برای @{username} ارسال شد.")
    elif result["skipped_no_profile"]:
        await message.answer(
            f"⚠️ @{username} هنوز اطلاعاتشو کامل نکرده، فاکتور نرفت "
            "(یادآوری براش فرستاده شد؛ بعد از تکمیل، دوباره از همینجا امتحان کن)."
        )
    elif result["failed_dm"]:
        await message.answer(f"⚠️ ارسال فاکتور به پیویِ @{username} شکست خورد.")
    else:
        await message.answer("⚠️ فاکتور ارسال نشد.")
