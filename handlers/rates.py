from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.products import CURRENCIES
from keyboards.rates import rate_currency_keyboard
from services import rate_service
from utils import parse_amount

router = Router()
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class SetRate(StatesGroup):
    rate = State()


async def _rates_view() -> tuple[str, object]:
    """متنِ لیستِ ارزها با نرخ فعلی + دکمه‌ی ویرایشِ هر ارز."""
    rates = await rate_service.get_all_rates()
    text = rate_service.format_rates_message(rates, CURRENCIES)
    text += "\n\n✏️ برای ویرایش نرخ، روی ارز موردنظر بزنید."
    keyboard = rate_currency_keyboard({r.currency: r.rate_to_toman for r in rates})
    return text, keyboard


@router.message(F.text == "💱 نرخ ارز")
async def rates_menu(message: Message, state: FSMContext):
    await state.clear()
    text, keyboard = await _rates_view()
    await message.answer(text, reply_markup=keyboard)


@router.callback_query(F.data.startswith("rate_currency:"))
async def pick_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data.split(":", 1)[1]
    if currency not in CURRENCIES:
        await callback.answer()
        return
    current = await rate_service.get_rate(currency)
    await state.clear()
    await state.update_data(currency=currency)
    await state.set_state(SetRate.rate)
    current_text = f"نرخ فعلی: {current:,.0f} تومان\n" if current else "هنوز نرخی ثبت نشده.\n"
    await callback.message.answer(
        f"✏️ ویرایش نرخ «{currency}»\n{current_text}"
        "نرخ جدید ۱ واحد به تومان رو فقط با عدد بفرست (مثال: 95000):\n"
        "(برای انصراف /cancel رو بزن)"
    )
    await callback.answer()


@router.message(SetRate.rate)
async def save_rate(message: Message, state: FSMContext):
    rate = parse_amount(message.text)
    if rate is None:
        await message.answer("لطفا فقط عدد مثبت وارد کنید. مثال: 95000")
        return

    data = await state.get_data()
    currency = data["currency"]
    await rate_service.upsert_rate(currency, rate)
    await state.clear()

    await message.answer(f"✅ نرخ ۱ {currency} = {rate:,.0f} تومان ثبت شد.", reply_markup=admin_main_menu())
    text, keyboard = await _rates_view()
    await message.answer(text, reply_markup=keyboard)
