from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import CallbackQuery, Message

from keyboards.cards import receipt_reissue_keyboard
from services import order_service

router = Router()


class ReissueInvoice(StatesGroup):
    """گرفتنِ مبلغِ جریمه (در پیوی) بعد از زدنِ «صدور مجدد» تو گروه/کانالِ رسیدها."""

    penalty = State()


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
    # بعد از رد شدن، دکمه‌ی «صدور مجدد» می‌مونه؛ بعد از تایید دکمه‌ای نمی‌مونه
    markup = receipt_reissue_keyboard(order_ids) if mark == "rejected" else None
    try:
        if callback.message.caption is not None:
            new_caption = f"{callback.message.caption}\n\n{status_line}"
            await callback.message.edit_caption(caption=new_caption, reply_markup=markup)
        else:
            new_text = f"{callback.message.text or ''}\n\n{status_line}"
            await callback.message.edit_text(new_text, reply_markup=markup)
    except Exception:
        pass

    await callback.answer(label)



@router.callback_query(F.data.startswith("receipt_re:"))
async def receipt_reissue(callback: CallbackQuery, state: FSMContext):
    """
    مرحله‌ی اول: کسی که دکمه رو زده، تو پیوی ازش مبلغ جریمه پرسیده میشه
    (چون تو گروه/کانال نمی‌شه ورودیِ متنی گرفت). ۰ یعنی بدون جریمه.
    """
    try:
        order_ids = [int(x) for x in callback.data.split(":", 1)[1].split(",") if x]
    except (IndexError, ValueError):
        await callback.answer("داده‌ی نامعتبر.", show_alert=True)
        return

    orders = [await order_service.get_order(i) for i in order_ids]
    if not any(
        o and o.status == "active" and o.stage == order_service.STAGE_RECEIPT_SENT and o.payment_mark == "rejected"
        for o in orders
    ):
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.answer("این فاکتور دیگه در وضعیتِ «رسید ردشده» نیست.", show_alert=True)
        return

    user_id = callback.from_user.id
    is_caption = callback.message.caption is not None
    try:
        await callback.bot.send_message(
            user_id,
            "🔁 <b>صدور مجدد فاکتور</b>\n\n"
            "مبلغ <b>جریمه</b> رو به تومان بفرستید (فقط عدد، مثلاً 50000).\n"
            "اگه جریمه‌ای نمی‌خواید <b>0</b> بفرستید.\n"
            "(برای انصراف /cancel بزنید)",
            parse_mode="HTML",
        )
    except TelegramForbiddenError:
        await callback.answer(
            "اول باید در پیوی ربات /start بزنید تا بتونم مبلغ جریمه رو از شما بپرسم.", show_alert=True
        )
        return

    # state رو برای «چتِ خصوصیِ کسی که دکمه رو زده» ست می‌کنیم، نه برای خودِ گروه/کانال
    private_state = FSMContext(
        storage=state.storage,
        key=StorageKey(bot_id=callback.bot.id, chat_id=user_id, user_id=user_id),
    )
    await private_state.clear()
    await private_state.set_state(ReissueInvoice.penalty)
    await private_state.update_data(
        order_ids=order_ids,
        channel_chat_id=callback.message.chat.id,
        channel_message_id=callback.message.message_id,
        channel_text=(callback.message.caption if is_caption else callback.message.text) or "",
        is_caption=is_caption,
    )
    await callback.answer("برای وارد کردن مبلغ جریمه، به پیوی ربات برید 👇")


def _parse_amount(text: str) -> float | None:
    trans = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
    cleaned = text.strip().translate(trans).replace(",", "").replace("٬", "")
    return float(cleaned) if cleaned.isdigit() else None


@router.message(StateFilter(ReissueInvoice.penalty), F.chat.type == "private", F.text)
async def receipt_reissue_amount(message: Message, state: FSMContext):
    """مرحله‌ی دوم: مبلغ جریمه گرفته شد؛ فاکتور دوباره صادر میشه."""
    if (message.text or "").startswith("/"):
        return  # /cancel و بقیه‌ی دستورات رو هندلر عمومی انجام میده

    penalty = _parse_amount(message.text)
    if penalty is None:
        await message.answer("لطفاً فقط عدد بفرستید (مثلاً 50000 یا 0 برای بدون جریمه).")
        return

    data = await state.get_data()
    await state.clear()

    result = await order_service.reissue_rejected_invoice(data["order_ids"], message.bot, penalty)

    if not result["ok"]:
        if result["reason"] == "not_rejected":
            await message.answer("این فاکتور دیگه در وضعیتِ «رسید ردشده» نیست (شاید قبلاً دوباره صادر شده).")
        else:
            await message.answer(
                "⚠️ ارسال فاکتور به پیویِ مشتری شکست خورد (شاید ربات رو بلاک کرده). "
                "دوباره از دکمه‌ی «🔁 صدور مجدد» امتحان کنید."
            )
        return

    # تیکِ ❌ کنار یوزرنیم تو کانال تاییدی‌ها دوباره به ▫️ برمی‌گرده
    for message_id in result["confirm_message_ids"]:
        await order_service.refresh_confirm_message(message.bot, message_id)

    who = message.from_user.full_name or (
        f"@{message.from_user.username}" if message.from_user.username else "یک کاربر"
    )
    penalty_text = f" با جریمه‌ی {penalty:,.0f} تومان" if penalty else ""
    status_line = f"🔁 فاکتور مجدداً صادر شد{penalty_text} — توسط {who}"
    new_text = f"{data.get('channel_text', '')}\n\n{status_line}"
    try:
        if data.get("is_caption"):
            await message.bot.edit_message_caption(
                chat_id=data["channel_chat_id"], message_id=data["channel_message_id"],
                caption=new_text, reply_markup=None,
            )
        else:
            await message.bot.edit_message_text(
                new_text, chat_id=data["channel_chat_id"], message_id=data["channel_message_id"],
                reply_markup=None,
            )
    except Exception:
        pass  # نبودنِ ویرایشِ پیامِ کانال نباید جلوی کار رو بگیره

    await message.answer(
        f"✅ فاکتور دوباره برای مشتری ارسال شد{penalty_text}.\n"
        f"💰 مبلغ کل: {result['total']:,.0f} تومان"
    )
