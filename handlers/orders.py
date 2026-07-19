from aiogram import Router, F
from aiogram.types import CallbackQuery

from config import GROUP_ID
from services import product_service, order_service, user_service
from keyboards.orders import (
    order_start_keyboard,
    product_options_keyboard,
    size_after_color_keyboard,
    start_bot_prompt_keyboard,
)

router = Router()


async def refresh_product_message(bot, product_id: int, keyboard=None) -> None:
    """کپشن پست محصول در گروه رو با لیست به‌روزِ سفارش‌دهنده‌ها ادیت می‌کند."""
    product = await product_service.get_product(product_id)
    if product is None or not product.group_message_id:
        return

    caption = await product_service.build_caption_with_buyers(product)
    
    # اگه کیبورد ندادیم، کیبورد اولیه رو میذاریم
    if keyboard is None:
        colors = product_service.get_colors(product)
        sizes = product_service.get_sizes(product)
        if colors or sizes:
            keyboard = product_options_keyboard(product_id, colors, sizes)
        else:
            keyboard = order_start_keyboard(product_id)

    try:
        await bot.edit_message_caption(
            chat_id=GROUP_ID,
            message_id=product.group_message_id,
            caption=caption,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
    except Exception:
        # پست‌های قدیمی‌تر ممکنه پیام متنی بوده باشن
        try:
            await bot.edit_message_text(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                text=caption,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        except Exception:
            pass


def _mention(user) -> str:
    return f"@{user.username}" if user.username else user.full_name


async def _finalize_order(bot, product_id: int, user, color, size) -> tuple[str, bool]:
    """
    سفارش رو ثبت و پیام گروه رو به‌روز می‌کند.
    خروجی: (status, dm_ok)
    """
    order, status = await order_service.create_order(
        product_id=product_id,
        user_id=user.id,
        username=user.username,
        full_name=user.full_name,
        color=color,
        size=size,
    )
    if order is None:
        return status, True

    # فقط کپشن رو به‌روز می‌کنیم (لیست سفارش‌دهندگان)
    await refresh_product_message(bot, product_id)

    # اگه خرید اولِ این کاربره، سعی می‌کنیم در پیوی اطلاعاتش رو بگیریم
    dm_ok = True
    if not await user_service.is_profile_completed(user.id):
        from handlers.customer import start_profile_collection
        dm_ok = await start_profile_collection(bot, user.id)

    return status, dm_ok


async def _prompt_start_bot_if_needed(bot, chat_id: int, user, dm_ok: bool) -> None:
    """اگه نتونستیم در پیوی به کاربر پیام بدیم، یه پیام موقت در گروه می‌فرستیم."""
    if dm_ok:
        return
    bot_info = await bot.get_me()
    # پیام رو به صورت ریپلای یا معمولی می‌فرستیم و بعد حذف می‌کنیم؟
    # بهتره یه پیام خیلی کوتاه بفرستیم که خودش حذف بشه
    # یا اصلاً نفرستیم - فقط callback answer بده
    pass  # فعلاً هیچی نمی‌فرستیم چون شلوغی میشه


@router.callback_query(F.data.startswith("order:start:"))
async def order_start(callback: CallbackQuery):
    _, _, product_id = callback.data.split(":")
    product_id = int(product_id)

    product = await product_service.get_product(product_id)
    if not product:
        await callback.answer("این محصول دیگر موجود نیست.", show_alert=True)
        return

    if await order_service.is_sold_out(product_id):
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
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
        # دکمه‌های رنگ/سایز رو مستقیماً زیر همون پست محصول نشون بده
        # (ادیت کیبورد پست اصلی)
        keyboard = product_options_keyboard(product_id, colors, sizes)
        await refresh_product_message(bot=callback.bot, product_id=product_id, keyboard=keyboard)
        await callback.answer("👇 لطفاً رنگ/سایز مورد نظرتون رو انتخاب کنید")
        return

    # محصول بدون رنگ و سایز - مستقیم ثبت می‌شه
    status, dm_ok = await _finalize_order(callback.bot, product_id, user, None, None)
    
    if status == "created":
        await callback.answer("✅ سفارش شما ثبت شد!", show_alert=True)
    elif status == "sold_out":
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
    else:
        await callback.answer("⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True)


@router.callback_query(F.data.startswith("order:color:"))
async def order_color_selected(callback: CallbackQuery):
    _, _, product_id, color_idx = callback.data.split(":")
    product_id = int(product_id)
    color_idx = int(color_idx)

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)
    color = colors[color_idx]

    if sizes:
        # سایزها رو نشون بده (ادیت کیبورد پست اصلی)
        keyboard = size_after_color_keyboard(product_id, color_idx, sizes)
        await refresh_product_message(bot=callback.bot, product_id=product_id, keyboard=keyboard)
        await callback.answer(f"🎨 رنگ انتخاب‌شده: {color} — حالا سایز رو انتخاب کنید")
        return

    # فقط رنگ داشتیم، سایز نداریم
    status, dm_ok = await _finalize_order(
        callback.bot, product_id, callback.from_user, color, None
    )
    
    # برگردون کیبورد رو به حالت اولیه
    await refresh_product_message(bot=callback.bot, product_id=product_id)

    if status == "created":
        await callback.answer(f"✅ سفارش شما با رنگ {color} ثبت شد!", show_alert=True)
    elif status == "sold_out":
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
    else:
        await callback.answer("⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True)


@router.callback_query(F.data.startswith("order:size:"))
async def order_size_selected(callback: CallbackQuery):
    _, _, product_id, color_idx, size_idx = callback.data.split(":")
    product_id = int(product_id)
    size_idx = int(size_idx)

    product = await product_service.get_product(product_id)
    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    color = colors[int(color_idx)] if color_idx != "-" else None
    size = sizes[size_idx]

    status, dm_ok = await _finalize_order(
        callback.bot, product_id, callback.from_user, color, size
    )
    
    # برگردون کیبورد رو به حالت اولیه
    await refresh_product_message(bot=callback.bot, product_id=product_id)

    if status == "created":
        msg = f"✅ سفارش شما"
        if color:
            msg += f" (رنگ: {color}"
        if size:
            msg += f"{'، ' if color else ' ('}سایز: {size})" if color else f"سایز: {size})"
        else:
            msg += ")"
        await callback.answer(msg + " ثبت شد!", show_alert=True)
    elif status == "sold_out":
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
    else:
        await callback.answer("⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True)