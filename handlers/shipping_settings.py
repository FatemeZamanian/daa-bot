from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import card_service, shipping_service
from keyboards.cards import card_select_keyboard
from keyboards.admin import admin_main_menu
from utils import parse_amount

router = Router()
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class SetShippingCost(StatesGroup):
    price = State()


def _methods_keyboard() -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=f"✏️ ویرایش {m}", callback_data=f"ship_cost:edit:{m}")]
        for m in shipping_service.CONFIGURABLE_METHODS
    ]
    rows.append([InlineKeyboardButton(text="💳 تعیین کارتِ هزینه ارسال", callback_data="ship_cost:card")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def _card_line() -> str:
    configured_id = await shipping_service.get_shipping_card_id()
    card = await shipping_service.get_shipping_card()
    if card is None:
        return "💳 کارتِ هزینه ارسال: هیچ کارت فعالی وجود نداره!"
    if configured_id == card.id:
        return f"💳 کارتِ هزینه ارسال: {card.title} ({card.card_number})"
    return f"💳 کارتِ هزینه ارسال: پیش‌فرض (اولین کارت فعال: {card.title} - {card.card_number})"


@router.message(F.text == "📮 هزینه ارسال (پست/ماهکس)")
async def show_shipping_costs(message: Message, state: FSMContext):
    await state.clear()
    costs = await shipping_service.get_all_costs()
    await message.answer(
        shipping_service.format_costs_message(costs) + "\n\n" + await _card_line(),
        reply_markup=_methods_keyboard(),
    )


@router.callback_query(F.data == "ship_cost:card")
async def choose_shipping_card(callback: CallbackQuery):
    cards = await card_service.get_active_cards()
    if not cards:
        await callback.answer("هیچ کارت فعالی وجود نداره. اول یه کارت اضافه کن.", show_alert=True)
        return
    keyboard = card_select_keyboard(cards, callback_prefix="ship_card")
    keyboard.inline_keyboard.append(
        [InlineKeyboardButton(text="↩️ پیش‌فرض (اولین کارت فعال)", callback_data="ship_card:default")]
    )
    await callback.message.answer(
        "فاکتورِ هزینه‌ی ارسال (درخواست ارسال مشتری‌ها) به کدوم کارت واریز بشه؟",
        reply_markup=keyboard,
    )
    await callback.answer()


@router.callback_query(F.data.startswith("ship_card:"))
async def set_shipping_card(callback: CallbackQuery):
    value = callback.data.split(":", 1)[1]
    if value == "default":
        await shipping_service.set_shipping_card_id(None)
        await callback.message.edit_text("✅ کارتِ هزینه ارسال روی حالت پیش‌فرض (اولین کارت فعال) برگشت.")
    else:
        card = await card_service.get_card(int(value))
        if card is None or not card.is_active:
            await callback.answer("این کارت دیگه فعال نیست.", show_alert=True)
            return
        await shipping_service.set_shipping_card_id(card.id)
        await callback.message.edit_text(f"✅ هزینه‌ی ارسال‌ها از این به بعد به کارتِ «{card.title}» واریز میشه.")
    await callback.answer()


@router.callback_query(F.data.startswith("ship_cost:edit:"))
async def edit_shipping_cost(callback: CallbackQuery, state: FSMContext):
    method = callback.data.split(":")[2]
    await state.set_state(SetShippingCost.price)
    await state.update_data(method=method)
    await callback.message.answer(f"هزینه‌ی جدیدِ «{method}» رو به تومان بفرست (فقط عدد):")
    await callback.answer()


@router.message(SetShippingCost.price)
async def set_shipping_cost(message: Message, state: FSMContext):
    value = parse_amount(message.text, allow_zero=True)
    if value is None:
        await message.answer("لطفاً فقط عدد بفرست، مثلاً: 200000")
        return

    data = await state.get_data()
    method = data["method"]
    await state.clear()

    await shipping_service.upsert_cost(method, value)
    await message.answer(f"✅ هزینه‌ی «{method}» به‌روزرسانی شد.", reply_markup=admin_main_menu())