from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

from config import ADMIN_IDS
from services import shipping_service
from keyboards.admin import admin_main_menu

router = Router()
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class SetShippingCost(StatesGroup):
    price = State()


def _methods_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=f"✏️ ویرایش {m}", callback_data=f"ship_cost:edit:{m}")]
            for m in shipping_service.CONFIGURABLE_METHODS
        ]
    )


@router.message(F.text == "📮 هزینه ارسال (پست/ماهکس)")
async def show_shipping_costs(message: Message, state: FSMContext):
    await state.clear()
    costs = await shipping_service.get_all_costs()
    await message.answer(
        shipping_service.format_costs_message(costs),
        reply_markup=_methods_keyboard(),
    )


@router.callback_query(F.data.startswith("ship_cost:edit:"))
async def edit_shipping_cost(callback: CallbackQuery, state: FSMContext):
    method = callback.data.split(":")[2]
    await state.set_state(SetShippingCost.price)
    await state.update_data(method=method)
    await callback.message.answer(f"هزینه‌ی جدیدِ «{method}» رو به تومان بفرست (فقط عدد):")
    await callback.answer()


@router.message(SetShippingCost.price)
async def set_shipping_cost(message: Message, state: FSMContext):
    text = message.text.strip().replace(",", "").replace("٬", "")
    if not text.isdigit():
        await message.answer("لطفاً فقط عدد بفرست، مثلاً: 200000")
        return

    data = await state.get_data()
    method = data["method"]
    await state.clear()

    await shipping_service.upsert_cost(method, float(text))
    await message.answer(f"✅ هزینه‌ی «{method}» به‌روزرسانی شد.", reply_markup=admin_main_menu())