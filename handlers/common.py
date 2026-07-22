from aiogram import Router, F
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.customer import customer_main_menu

router = Router()
# دستورات عمومی مثل /cancel فقط توی پیوی معنا دارن
router.message.filter(F.chat.type == "private")


@router.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext):
    from handlers.customer import _pending_profile

    current_state = await state.get_state()
    had_profile = bool(message.from_user and message.from_user.id in _pending_profile)

    if current_state is None and not had_profile:
        await message.answer("در حال حاضر عملیاتی برای لغو وجود ندارد.")
        return

    if current_state is not None:
        await state.clear()

    if had_profile:
        _pending_profile.pop(message.from_user.id, None)

    menu = admin_main_menu() if message.from_user.id in ADMIN_IDS else customer_main_menu()
    await message.answer("عملیات لغو شد. ❌", reply_markup=menu)