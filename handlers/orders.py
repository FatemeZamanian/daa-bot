from aiogram import Router, F
from aiogram.types import CallbackQuery

from config import GROUP_ID
from services import product_service, order_service, user_service
from keyboards.orders import order_start_keyboard, color_select_keyboard, size_select_keyboard

router = Router()


async def refresh_product_message(bot, product_id: int) -> None:
    """کپشن پست محصول در گروه رو با لیست به‌روزِ سفارش‌دهنده‌ها ادیت می‌کند."""
    product = await product_service.get_product(product_id)
    if product is None or not product.group_message_id:
        return

    orders = await order_service.get_active_orders_for_product(product_id)
    buyers = []
    for i, o in enumerate(orders, start=1):
        handle = f"@{o.username}" if o.username else (o.full_name or str(o.user_id))
        buyers.append(f"{i}. {handle}")

    caption = product_service.build_caption(product, buyers)
    try:
        await bot.edit_message_text(
            chat_id=GROUP_ID,
            message_id=product.group_message_id,
            text=caption,
            parse_mode="HTML",
            reply_markup=order_start_keyboard(product_id),
        )
    except Exception:
        # مثلا اگر پیام قبلا حذف شده باشه، جلوی کرش کردن ربات رو می‌گیریم
        pass


def _mention(user) -> str:
    return f"@{user.username}" if user.username else user.full_name


async def _finalize_order(bot, product_id: int, user, color, size) -> bool:
    """سفارش رو ثبت و پیام گروه رو به‌روز می‌کند. اگر تکراری باشد False برمی‌گرداند."""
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

    await refresh_product_message(bot, product_id)

    # اگه خرید اولِ این کاربره، سعی می‌کنیم در پیوی اطلاعاتش رو بگیریم.
    # اگه ربات رو استارت نزده باشه و نشه پیوی داد، این مرحله فقط بی‌صدا رد میشه
    # و ثبتِ خودِ سفارش (که همین الان انجام شد) هیچ وابستگی‌ای به این مرحله نداره.
    if not await user_service.is_profile_completed(user.id):
        from handlers.customer import start_profile_collection

        await start_profile_collection(bot, user.id)

    return True


@router.callback_query(F.data.startswith("order:start:"))
async def order_start(callback: CallbackQuery):
    _, _, product_id = callback.data.split(":")
    product_id = int(product_id)

    product = await product_service.get_product(product_id)
    if not product:
        await callback.answer("این محصول دیگر موجود نیست.", show_alert=True)
        return

    user = callback.from_user
    if not user.username:
        await callback.answer(
            "برای ثبت سفارش باید یک یوزرنیم (Username) برای اکانت تلگرام‌تون تنظیم کنید "
            "(تنظیمات ⟵ ویرایش پروفایل ⟵ Username) و بعد دوباره روی دکمه بزنید.",
            show_alert=True,
        )
        return

    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    if colors or sizes:
        # انتخاب رنگ/سایز همینجا داخل گروه انجام میشه (به‌صورت ریپلای روی پست محصول)، نه در پیوی
        if colors:
            text = f"{_mention(user)} لطفا رنگ مورد نظرتون برای «{product.title}» رو انتخاب کنید:"
            keyboard = color_select_keyboard(product_id, user.id, colors)
        else:
            text = f"{_mention(user)} لطفا سایز مورد نظرتون برای «{product.title}» رو انتخاب کنید:"
            keyboard = size_select_keyboard(product_id, user.id, "-", sizes)

        await callback.message.reply(text, reply_markup=keyboard)
        await callback.answer()
        return

    # محصول بدون رنگ و سایز - مستقیم ثبت می‌شه
    ok = await _finalize_order(callback.bot, product_id, user, None, None)
    await callback.answer(
        "سفارش شما ثبت شد ✅" if ok else "شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True
    )


@router.callback_query(F.data.startswith("order:color:"))
async def order_color_selected(callback: CallbackQuery):
    _, _, product_id, target_user_id, color_idx = callback.data.split(":")
    product_id, target_user_id = int(product_id), int(target_user_id)

    if callback.from_user.id != target_user_id:
        await callback.answer("این دکمه برای شما نیست.", show_alert=True)
        return

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    color = colors[int(color_idx)]

    if sizes:
        await callback.message.edit_text(
            f"رنگ انتخاب‌شده: {color}\nحالا سایز مورد نظر رو انتخاب کنید:",
            reply_markup=size_select_keyboard(product_id, target_user_id, color_idx, sizes),
        )
        await callback.answer()
        return

    ok = await _finalize_order(callback.bot, product_id, callback.from_user, color, None)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.answer(
        "✅ سفارش شما ثبت شد." if ok else "⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True
    )


@router.callback_query(F.data.startswith("order:size:"))
async def order_size_selected(callback: CallbackQuery):
    _, _, product_id, target_user_id, color_idx, size_idx = callback.data.split(":")
    product_id, target_user_id = int(product_id), int(target_user_id)

    if callback.from_user.id != target_user_id:
        await callback.answer("این دکمه برای شما نیست.", show_alert=True)
        return

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    color = colors[int(color_idx)] if color_idx != "-" else None
    size = sizes[int(size_idx)]

    ok = await _finalize_order(callback.bot, product_id, callback.from_user, color, size)
    try:
        await callback.message.delete()
    except Exception:
        pass
    await callback.answer(
        "✅ سفارش شما ثبت شد." if ok else "⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True
    )
