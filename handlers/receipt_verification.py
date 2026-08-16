from aiogram import Router, F
from aiogram.types import CallbackQuery

from services import order_service

router = Router()
# عمداً این روتر محدود به ADMIN_IDS یا پیوی نیست؛ هر کسی تو گروه/کانال کارت
# می‌تونه رسید رو تایید/رد کنه


@router.callback_query(F.data.startswith("receipt_ok:"))
async def receipt_verify(callback: CallbackQuery):
    await _handle_receipt_mark(callback, mark="verified", label="✅ تایید شد")


@router.callback_query(F.data.startswith("receipt_no:"))
async def receipt_reject(callback: CallbackQuery):
    await _handle_receipt_mark(callback, mark="rejected", label="❌ رد شد")


async def _handle_receipt_mark(callback: CallbackQuery, *, mark: str, label: str) -> None:
    try:
        ids_str = callback.data.split(":", 1)[1]
        order_ids = [int(x) for x in ids_str.split(",") if x]
    except (IndexError, ValueError):
        await callback.answer("داده‌ی نامعتبر.", show_alert=True)
        return

    if not order_ids:
        await callback.answer("سفارشی پیدا نشد.", show_alert=True)
        return

    updated_orders = await order_service.set_payment_mark(order_ids, mark)

    # ممکنه سفارش‌های یک رسید به چند محصول (و در نتیجه چند پیامِ کانال تاییدی) مربوط باشن
    confirm_message_ids = {o.confirm_message_id for o in updated_orders if o.confirm_message_id}
    for message_id in confirm_message_ids:
        await order_service.refresh_confirm_message(callback.bot, message_id)

    who = callback.from_user.full_name or (
        f"@{callback.from_user.username}" if callback.from_user.username else "یک کاربر"
    )
    status_line = f"{label} — توسط {who}"
    try:
        if callback.message.caption is not None:
            new_caption = f"{callback.message.caption}\n\n{status_line}"
            await callback.message.edit_caption(caption=new_caption, reply_markup=None)
        else:
            new_text = f"{callback.message.text or ''}\n\n{status_line}"
            await callback.message.edit_text(new_text, reply_markup=None)
    except Exception:
        pass

    await callback.answer(label)
