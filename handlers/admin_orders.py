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


def _order_text(order, product_title: str) -> str:
    variant = " / ".join(x for x in [order.color, order.size] if x)
    variant_text = f" ({variant})" if variant else ""
    name = f"@{order.username}" if order.username else (order.full_name or str(order.user_id))
    created = order.created_at.strftime("%Y-%m-%d %H:%M") if order.created_at else "-"
    return f"🧾 سفارش #{order.id}\n📦 {product_title}{variant_text}\n👤 {name} — {order.user_id}\n🕒 {created}"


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