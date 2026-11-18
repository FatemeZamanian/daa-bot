from aiogram import Router, F
from aiogram.types import CallbackQuery

from config import GROUP_ID
from services import product_service, order_service, user_service
from keyboards.orders import start_bot_prompt_keyboard

router = Router()


async def refresh_product_message(bot, product_id: int) -> None:
    """کپشن پست محصول رو با لیست به‌روزِ سفارش‌دهنده‌ها ادیت می‌کند."""
    product = await product_service.get_product(product_id)
    if product is None or not product.group_message_id:
        return

    caption = await product_service.build_caption_with_buyers(product)
    keyboard = product_service.order_keyboard_for_product(product)

    try:
        await bot.edit_message_text(
            chat_id=GROUP_ID,
            message_id=product.group_message_id,
            text=caption,
            parse_mode="HTML",
            reply_markup=keyboard,
        )
    except Exception:
        try:
            await bot.edit_message_caption(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                caption=caption,
                parse_mode="HTML",
                reply_markup=keyboard,
            )
        except Exception:
            pass


def _mention(user) -> str:
    return f"@{user.username}" if user.username else user.full_name


async def _finalize_order(bot, product_id: int, user, color, size) -> tuple[str, bool]:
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

    await refresh_product_message(bot, product_id)

    return status, True


@router.callback_query(F.data.startswith("order:combo:"))
async def order_combo_selected(callback: CallbackQuery):
    # سفارش فقط از داخل گروه مجاز است — پیوی فقط برای مشاهده‌ی لیست محصولات
    if not callback.message or callback.message.chat.id != GROUP_ID:
        await callback.answer(
            "⛔ ثبت سفارش فقط از داخل گروه امکان‌پذیر است.\n"
            "لطفاً از پست محصول در گروه سفارش ثبت کنید.",
            show_alert=True,
        )
        return

    _, _, product_id, color_idx, size_idx = callback.data.split(":")
    product_id = int(product_id)

    from config import ADMIN_IDS

    if callback.from_user.id in ADMIN_IDS:
        await callback.answer(
            "⛔ حساب‌های ادمین نمی‌تونن سفارش ثبت کنن (برای جلوگیری از تداخل با کارهای مدیریتی).",
            show_alert=True,
        )
        return

    product = await product_service.get_product(product_id)
    if not product:
        await callback.answer("این محصول دیگر موجود نیست.", show_alert=True)
        return

    if product_service.is_expired(product):
        await callback.answer("⛔ مهلت ثبت سفارش این محصول به پایان رسیده است.", show_alert=True)
        await refresh_product_message(callback.bot, product_id)
        return

    if product.order_disabled:
        await callback.answer("⛔ ثبت سفارش این محصول موقتاً غیرفعال شده است.", show_alert=True)
        await refresh_product_message(callback.bot, product_id)
        return

    if await order_service.is_sold_out(product_id):
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
        return

    user = callback.from_user
    if not user.username:
        await callback.answer(
            "برای ثبت سفارش باید یک یوزرنیم (Username) برای اکانت تلگرام‌تون تنظیم کنید.",
            show_alert=True,
        )
        return

    if not await user_service.is_known(user.id):
        me = await callback.bot.get_me()
        await callback.answer(
            f"⛔ سفارش شما ثبت نشد.\n"
            f"اول باید ربات رو استارت کنید، بعد دوباره روی همین دکمه بزنید.",
            show_alert=True,
        )
        try:
            await callback.message.reply(
                f"{_mention(user)} برای ثبت سفارش، اول باید ربات رو استارت کنید 👇",
                reply_markup=start_bot_prompt_keyboard(me.username),
            )
        except Exception:
            pass
        return

    colors = product_service.get_colors(product)
    sizes = product_service.get_sizes(product)

    try:
        color = colors[int(color_idx)] if color_idx != "-" else None
        size = sizes[int(size_idx)] if size_idx != "-" else None
    except (IndexError, ValueError):
        # ادمین بعد از پست‌شدن، رنگ/سایزهای محصول رو ویرایش کرده و این دکمه کهنه‌ست
        await callback.answer(
            "گزینه‌های این محصول تغییر کرده. پست به‌روز شد، لطفاً دوباره انتخاب کنید.", show_alert=True
        )
        await refresh_product_message(callback.bot, product_id)
        return

    status, dm_ok = await _finalize_order(
        callback.bot, product_id, user, color, size
    )

    if status == "created":
        msg = "✅ سفارش شما ثبت شد"
        parts = []
        if color:
            parts.append(f"رنگ: {color}")
        if size:
            parts.append(f"سایز: {size}")
        if parts:
            msg += f" ({'، '.join(parts)})"
        msg += "!"
        await callback.answer(msg, show_alert=True)
    elif status == "expired":
        await callback.answer("⛔ مهلت ثبت سفارش این محصول به پایان رسیده است.", show_alert=True)
        await refresh_product_message(callback.bot, product_id)
    elif status == "disabled":
        await callback.answer("⛔ ثبت سفارش این محصول موقتاً غیرفعال شده است.", show_alert=True)
        await refresh_product_message(callback.bot, product_id)
    elif status == "admin":
        await callback.answer(
            "⛔ حساب‌های ادمین نمی‌تونن سفارش ثبت کنن (برای جلوگیری از تداخل با کارهای مدیریتی).",
            show_alert=True,
        )
    elif status == "sold_out":
        await callback.answer("⛔ این محصول تمام شده است.", show_alert=True)
    else:
        await callback.answer("⚠️ شما قبلا این محصول رو سفارش داده‌اید.", show_alert=True)