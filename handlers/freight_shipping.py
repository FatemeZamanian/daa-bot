"""
درخواست ارسال.

مشتری از منوی «🚚 درخواست ارسال» (بعد از تکمیل اجباریِ نام/آدرس/تلفن) روش ارسال رو
انتخاب می‌کنه و درخواستش ذخیره میشه (بدون فاکتور، هزینه یا رسید).
ادمین از «📋 درخواست‌های ارسال» تایید یا ردش می‌کنه.
"""

import logging

from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import shipping_request_service, user_service
from utils import fmt_tehran

logger = logging.getLogger(__name__)

router = Router()
# فقط توی پیوی کار می‌کنه
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.message.chat.type == "private")

_METHODS = {"post": "پست", "mahex": "ماهکس", "inperson": "حضوری", "courier": "پیک"}
_ICONS = {"post": "📮", "mahex": "🚌", "inperson": "🏬", "courier": "🛵"}


async def send_shipping_options(bot, chat_id: int) -> None:
    rows = [
        [InlineKeyboardButton(text=f"{_ICONS[code]} {label}", callback_data=f"reqship:{code}")]
        for code, label in _METHODS.items()
    ]
    await bot.send_message(
        chat_id, "🚚 روش ارسال رو انتخاب کنید:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
    )


@router.message(F.text == "🚚 درخواست ارسال")
async def request_shipping(message: Message, state: FSMContext):
    if message.from_user.id in ADMIN_IDS:
        return

    # تکمیل اطلاعات (نام/آدرس/تلفن) برای درخواست ارسال اجباریه
    if not await user_service.is_profile_completed(message.from_user.id):
        from handlers.customer import start_profile_collection

        await start_profile_collection(message.bot, message.from_user.id, state, then_shipping=True)
        return

    await send_shipping_options(message.bot, message.from_user.id)


@router.callback_query(F.data.startswith("reqship:"))
async def customer_pick_shipping_method(callback: CallbackQuery, state: FSMContext):
    if callback.from_user.id in ADMIN_IDS:
        await callback.answer("⛔ حساب ادمین نمی‌تونه درخواست ارسال ثبت کنه.", show_alert=True)
        return

    if not await user_service.is_profile_completed(callback.from_user.id):
        await callback.answer("اول باید اطلاعاتتون (نام، آدرس، تلفن) رو تکمیل کنید.", show_alert=True)
        from handlers.customer import start_profile_collection

        await start_profile_collection(callback.bot, callback.from_user.id, state, then_shipping=True)
        return

    label = _METHODS.get(callback.data.split(":", 1)[1])
    if label is None:
        await callback.answer()
        return

    user = callback.from_user
    await shipping_request_service.save_request(user.id, user.username, user.full_name, label)
    await callback.answer("درخواست ثبت شد ✅")
    try:
        await callback.message.edit_text(f"✅ درخواست ارسال شما ثبت شد.\nروش ارسال: {label}\nمنتظر تایید ادمین باشید.")
    except Exception:
        pass


# ==================== بخش ادمین ====================

PAGE = 30


@router.message(F.text == "📋 درخواست‌های ارسال", F.from_user.id.in_(ADMIN_IDS))
async def list_requests(message: Message, state: FSMContext):
    await state.clear()
    requests = await shipping_request_service.get_pending()
    if not requests:
        await message.answer("درخواست ارسالِ در انتظاری وجود ندارد.")
        return

    for r in requests[:PAGE]:
        who = f"@{r.username}" if r.username else (r.full_name or str(r.user_id))
        text = (
            f"📦 درخواست #{r.id}\n👤 {who}\nنام: {r.real_name or '—'}\nتلفن: {r.phone or '—'}\n"
            f"آدرس: {(r.address or '—')[:1000]}\n🚚 روش ارسال: {r.method}\n🕒 {fmt_tehran(r.created_at)}"
        )
        keyboard = InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text="✅ تایید", callback_data=f"shipreq:approved:{r.id}"),
            InlineKeyboardButton(text="❌ رد", callback_data=f"shipreq:rejected:{r.id}"),
        ]])
        await message.answer(text, reply_markup=keyboard, parse_mode=None)
    if len(requests) > PAGE:
        await message.answer(f"{len(requests) - PAGE} درخواست دیگه مونده؛ بعد از بررسیِ این‌ها دوباره دکمه رو بزنید.")


@router.callback_query(F.data.startswith("shipreq:"), F.from_user.id.in_(ADMIN_IDS))
async def decide_request(callback: CallbackQuery):
    _, status, request_id = callback.data.split(":")
    request = await shipping_request_service.decide(int(request_id), status)
    if request is None:
        await callback.answer("این درخواست قبلاً بررسی شده.", show_alert=True)
        return

    result = "✅ تایید شد" if status == "approved" else "❌ رد شد"
    await callback.answer(result)
    try:
        await callback.message.edit_text(f"{callback.message.text}\n\n{result}", parse_mode=None)
    except Exception:
        pass
    try:
        await callback.bot.send_message(request.user_id, f"درخواست ارسال شما ({request.method}) {result}.")
    except Exception:
        logger.warning("اطلاع‌رسانیِ درخواست ارسال #%s به کاربر شکست خورد", request.id, exc_info=True)
        await callback.message.answer("⚠️ پیام به کاربر ارسال نشد.")
