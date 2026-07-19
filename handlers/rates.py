from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.rates import rate_currency_keyboard
from services import rate_service

router = Router()
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class SetRate(StatesGroup):
    currency = State()
    rate = State()


@router.message(F.text == "💱 نرخ ارز")
async def rates_menu(message: Message, state: FSMContext):
    rates = await rate_service.get_all_rates()
    await message.answer(rate_service.format_rates_message(rates))
    await state.clear()
    await state.set_state(SetRate.currency)
    await message.answer(
        "برای بروزرسانی، واحد ارزی رو انتخاب کنید:\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)",
        reply_markup=rate_currency_keyboard(),
    )


@router.callback_query(SetRate.currency, F.data.startswith("rate_currency:"))
async def pick_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data.split(":", 1)[1]
    await state.update_data(currency=currency)
    await state.set_state(SetRate.rate)
    await callback.message.answer(
        f"نرخ ۱ «{currency}» به تومان رو فقط با عدد وارد کنید (مثال: 95000):"
    )
    await callback.answer()


@router.message(SetRate.rate)
async def save_rate(message: Message, state: FSMContext):
    try:
        rate = float(message.text.replace(",", "").replace("،", "").strip())
        if rate <= 0:
            raise ValueError
    except (ValueError, AttributeError):
        await message.answer("لطفا فقط عدد مثبت وارد کنید. مثال: 95000")
        return

    data = await state.get_data()
    currency = data["currency"]
    await rate_service.upsert_rate(currency, rate)
    await state.clear()

    rates = await rate_service.get_all_rates()
    await message.answer(
        f"✅ نرخ ۱ {currency} = {rate:,.0f} تومان ثبت شد.\n\n"
        + rate_service.format_rates_message(rates),
        reply_markup=admin_main_menu(),
    )
