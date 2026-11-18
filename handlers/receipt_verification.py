from aiogram import Router, F
from aiogram.exceptions import TelegramForbiddenError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.base import StorageKey
from aiogram.types import CallbackQuery, Message

from keyboards.cards import receipt_reissue_keyboard
from services import order_service
from utils import parse_amount

router = Router()


class ReissueInvoice(StatesGroup):
    """گرفتنِ مبلغِ جریمه (در پیوی) بعد از زدنِ «صدور مجدد» تو گروه/کانالِ رسیدها."""

    penalty = State()


# عمداً این روتر محدود به ADMIN_IDS یا پیوی نیست؛ هر کسی تو گروه/کانال کارت
# می‌تونه رسید رو تایید/رد کنه


async def _resolve_order_ids(data: str) -> list[int]:
    """
    فرمتِ جدید: «<prefix>:<user_id>:<invoice_message_id>» (سفارش‌ها از دیتابیس پیدا میشن)
    فرمتِ قدیمی: «<prefix>:1,2,3» (برای دکمه‌هایی که قبل از این آپدیت تو گروه‌ها فرستاده شدن)
    """
    payload = data.split(":", 1)[1]
    parts = payload.split(":")
    if len(parts) == 2:
        orders = await order_service.get_orders_by_invoice(int(parts[0]), int(parts[1]))
        return [o.id for o in orders]
    return [int(x) for x in payload.split(",") if x]


@router.callback_query(F.data.startswith("receipt_ok:"))
async def receipt_verify(callback: CallbackQuery):
    await _handle_receipt_mark(callback, mark="verified", label="✅ تایید شد")


@router.callback_query(F.data.startswith("receipt_no:"))
async def receipt_reject(callback: CallbackQuery):
    await _handle_receipt_mark(callback, mark="rejected", label="❌ رد شد")


async def _handle_receipt_mark(callback: CallbackQuery, *, mark: str, label: str) -> None:
    try:
        order_ids = await _resolve_order_ids(callback.data)
    except (IndexError, ValueError):
        await callback.answer("داده‌ی نامعتبر.", show_alert=True)
        return

    if not order_ids:
        await callback.answer("سفارشی پیدا نشد.", show_alert=True)
        return

    updated_orders = await order_service.set_payment_mark(order_ids, mark)
    if not updated_orders:
        # دکمه‌ی کهنه: فاکتور دوباره صادر شده، سفارش لغو شده یا رسیدش دیگه در انتظارِ بررسی نیست
        try:
            await callback.message.edit_reply_markup(reply_markup=None)
        except Exception:
            pass
        await callback.answer("این رسید دیگه در انتظارِ بررسی نیست (شاید فاکتور دوباره صادر یا سفارش لغو شده).", show_alert=True)
        return
    order_ids = [o.id for o in updated_orders]

    # ممکنه سفارش‌های یک رسید به چند محصول (و در نتیجه چند پیامِ کانال تاییدی) مربوط باشن
    confirm_message_ids = {o.confirm_message_id for o in updated_orders if o.confirm_message_id}
    for message_id in confirm_message_ids:
        await order_service.refresh_confirm_message(callback.bot, message_id)

    who = callback.from_user.full_name or (
        f"@{callback.from_user.username}" if callback.from_user.username else "یک کاربر"
    )
    status_line = f"{label} — توسط {who}"
    # بعد از رد شدن، دکمه‌ی «صدور مجدد» می‌مونه؛ بعد از تایید دکمه‌ای نمی‌مونه
    first = updated_orders[0]
    markup = (
        receipt_reissue_keyboard(first.user_id, first.invoice_message_id) if mark == "rejected" else None
    )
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
        order_ids = await _resolve_order_ids(callback.data)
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
    return parse_amount(text, allow_zero=True)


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
