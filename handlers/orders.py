from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.types import CallbackQuery

from config import GROUP_ID
from services import product_service, order_service
from keyboards.orders import order_start_keyboard, color_select_keyboard, size_select_keyboard

router = Router()


def _build_caption(product, buyers: list[str]) -> str:
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    lines = [f"🛍 <b>{product.title}</b>", ""]
    if product.description:
        lines.append(product.description)
        lines.append("")
    lines.append(f"💰 قیمت: {product.price:,.0f} تومان")
    if product.code:
        lines.append(f"🔖 کد محصول: {product.code}")
    if colors:
        lines.append(f"🎨 رنگ‌بندی: {', '.join(colors)}")
    if sizes:
        lines.append(f"📏 سایزبندی: {', '.join(sizes)}")

    lines.append("")
    if buyers:
        lines.append("✅ <b>سفارش‌دهندگان:</b>")
        lines.extend(buyers)
    else:
        lines.append("برای ثبت سفارش روی دکمه زیر بزنید 👇")

    return "\n".join(lines)


async def _rebuild_caption(product_id: int) -> str:
    product = await product_service.get_product(product_id)
    orders = await order_service.get_orders_for_product(product_id)

    buyers = []
    for o in orders:
        name = f"@{o.username}" if o.username else (o.full_name or str(o.user_id))
        variant = " / ".join(x for x in [o.color, o.size] if x)
        variant_text = f" ({variant})" if variant else ""
        buyers.append(f"👤 {name} — <code>{o.user_id}</code>{variant_text}")

    return _build_caption(product, buyers)


async def _finalize_order(bot, product_id: int, orig_msg_id: int, user, color, size) -> bool:
    """سفارش رو ثبت و پیام گروه رو با آیدی کاربر آپدیت می‌کند. اگر تکراری باشد False برمی‌گرداند."""
    order = await order_service.create_order(
        product_id=product_id,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        color=color,
        size=size,
    )
    if order is None:
        return False

    caption = await _rebuild_caption(product_id)
    try:
        await bot.edit_message_text(
            chat_id=GROUP_ID,
            message_id=orig_msg_id,
            text=caption,
            parse_mode="HTML",
            reply_markup=order_start_keyboard(product_id, orig_msg_id),
        )
    except Exception:
        # مثلا اگر پیام قبلا حذف شده باشه، جلوی کرش کردن ربات رو می‌گیریم
        pass
    return True


@router.callback_query(F.data.startswith("order:start:"))
async def order_start(callback: CallbackQuery):
    _, _, product_id, orig_msg_id = callback.data.split(":")
    product_id, orig_msg_id = int(product_id), int(orig_msg_id)

    product = await product_service.get_product(product_id)
    if not product:
        await callback.answer("این محصول دیگر موجود نیست.", show_alert=True)
        return

    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    user = callback.from_user

    if colors or sizes:
        # اگر محصول رنگ یا سایز داشته باشه، انتخاب اونها رو در پیوی کاربر انجام می‌دیم
        try:
            if colors:
                await callback.bot.send_message(
                    user.id,
                    f"سفارش «{product.title}»\nلطفا رنگ مورد نظر رو انتخاب کنید:",
                    reply_markup=color_select_keyboard(product_id, orig_msg_id, colors),
                )
            else:
                await callback.bot.send_message(
                    user.id,
                    f"سفارش «{product.title}»\nلطفا سایز مورد نظر رو انتخاب کنید:",
                    reply_markup=size_select_keyboard(product_id, orig_msg_id, "-", sizes),
                )
        except TelegramForbiddenError:
            await callback.answer(
                "لطفا ابتدا در ربات دستور /start رو بزنید، سپس دوباره روی دکمه ثبت سفارش بزنید.",
                show_alert=True,
            )
            return

        await callback.answer("جهت ادامه ثبت سفارش به پیوی ربات مراجعه کنید 📩", show_alert=True)
        return

    # محصول بدون رنگ و سایز - مستقیم ثبت می‌شه
    ok = await _finalize_order(callback.bot, product_id, orig_msg_id, user, None, None)
    await callback.answer(
        "سفارش شما ثبت شد ✅" if ok else "شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True
    )


@router.callback_query(F.data.startswith("order:color:"))
async def order_color_selected(callback: CallbackQuery):
    _, _, product_id, orig_msg_id, color_idx = callback.data.split(":")
    product_id, orig_msg_id = int(product_id), int(orig_msg_id)

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    color = colors[int(color_idx)]

    if sizes:
        await callback.message.edit_text(
            f"رنگ انتخاب‌شده: {color}\nحالا سایز مورد نظر رو انتخاب کنید:",
            reply_markup=size_select_keyboard(product_id, orig_msg_id, color_idx, sizes),
        )
        await callback.answer()
        return

    ok = await _finalize_order(callback.bot, product_id, orig_msg_id, callback.from_user, color, None)
    await callback.message.edit_text(
        "✅ سفارش شما ثبت شد." if ok else "⚠️ شما قبلا این محصول رو سفارش داده‌اید."
    )
    await callback.answer()


@router.callback_query(F.data.startswith("order:size:"))
async def order_size_selected(callback: CallbackQuery):
    _, _, product_id, orig_msg_id, color_idx, size_idx = callback.data.split(":")
    product_id, orig_msg_id = int(product_id), int(orig_msg_id)

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    color = colors[int(color_idx)] if color_idx != "-" else None
    size = sizes[int(size_idx)]

    ok = await _finalize_order(callback.bot, product_id, orig_msg_id, callback.from_user, color, size)
    await callback.message.edit_text(
        "✅ سفارش شما ثبت شد." if ok else "⚠️ شما قبلا این محصول رو سفارش داده‌اید."
    )
    await callback.answer()