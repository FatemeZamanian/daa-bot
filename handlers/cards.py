from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.cards import card_toggle_keyboard
from services import card_service

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class AddCard(StatesGroup):
    title = State()
    card_number = State()
    holder_name = State()
    chat_id = State()


def _extract_forwarded_chat_id(message: Message) -> int | None:
    """
    آیدی گروه/کانال مبدأ رو از یک پیام فورواردشده استخراج می‌کنه.
    هم فرمت جدید (forward_origin - Bot API 7+) و هم فرمت قدیمی (forward_from_chat)
    رو پشتیبانی می‌کنه.
    """
    origin = getattr(message, "forward_origin", None)
    if origin is not None:
        chat = getattr(origin, "chat", None) or getattr(origin, "sender_chat", None)
        if chat is not None:
            return chat.id

    forward_from_chat = getattr(message, "forward_from_chat", None)
    if forward_from_chat is not None:
        return forward_from_chat.id

    return None


@router.message(F.text == "💳 لیست کارت‌ها")
async def list_cards(message: Message):
    cards = await card_service.get_all_cards()
    if not cards:
        await message.answer("هنوز هیچ کارتی ثبت نشده. با «➕ افزودن کارت» یکی اضافه کن.")
        return

    await message.answer(f"💳 {len(cards)} کارت ثبت‌شده:")
    for c in cards:
        await message.answer(
            card_service.format_card(c),
            reply_markup=card_toggle_keyboard(c.id, is_active=c.is_active),
        )


@router.callback_query(F.data.startswith("card_toggle:"))
async def toggle_card(callback: CallbackQuery):
    card_id = int(callback.data.split(":")[1])
    card = await card_service.get_card(card_id)
    if card is None:
        await callback.answer("کارت پیدا نشد.", show_alert=True)
        return

    updated = await card_service.set_card_active(card_id, not card.is_active)
    await callback.message.edit_text(
        card_service.format_card(updated),
        reply_markup=card_toggle_keyboard(updated.id, is_active=updated.is_active),
    )
    await callback.answer("✅ به‌روز شد")


@router.message(F.text == "➕ افزودن کارت")
async def add_card_start(message: Message, state: FSMContext):
    await state.clear()
    await state.set_state(AddCard.title)
    await message.answer(
        "یک عنوان کوتاه برای شناسایی این کارت بفرست (مثلاً «کارت ملی - حساب اصلی»):\n"
        "(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )


@router.message(AddCard.title)
async def get_card_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text.strip())
    await state.set_state(AddCard.card_number)
    await message.answer("شماره کارت رو بفرست:")


@router.message(AddCard.card_number)
async def get_card_number(message: Message, state: FSMContext):
    await state.update_data(card_number=message.text.strip())
    await state.set_state(AddCard.holder_name)
    await message.answer("نام صاحب کارت رو بفرست (یا برای رد شدن بنویس -):")


@router.message(AddCard.holder_name)
async def get_card_holder(message: Message, state: FSMContext):
    text = message.text.strip()
    holder_name = None if text == "-" else text
    await state.update_data(holder_name=holder_name)
    await state.set_state(AddCard.chat_id)
    await message.answer(
        "حالا یک پیام از گروه/کانالی که رسیدهای این کارت باید توش جمع بشه رو "
        "به همینجا فوروارد کن.\n"
        "(اگه فوروارد جواب نداد، می‌تونی مستقیم آیدی عددی گروه/کانال رو بفرستی - "
        "معمولاً با -100 شروع میشه)"
    )


@router.message(AddCard.chat_id)
async def get_card_chat_id(message: Message, state: FSMContext):
    chat_id = _extract_forwarded_chat_id(message)

    if chat_id is None:
        text = (message.text or "").strip()
        try:
            chat_id = int(text)
        except ValueError:
            await message.answer(
                "متوجه گروه/کانال نشدم 🤔 یا پیام رو مستقیم فوروارد کن، یا آیدی عددیش رو بفرست."
            )
            return

    data = await state.get_data()
    card = await card_service.create_card(
        title=data["title"],
        card_number=data["card_number"],
        chat_id=chat_id,
        holder_name=data.get("holder_name"),
    )
    await state.clear()
    await message.answer(
        f"✅ کارت ثبت شد:\n\n{card_service.format_card(card)}",
        reply_markup=admin_main_menu(),
    )
