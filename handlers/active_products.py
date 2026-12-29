import logging
"""
مدیریت سریعِ محصولاتِ فعال (پست‌شده در گروه و هنوز از نظر زمانی منقضی نشده).

از داخل «📦 محصولات» → «📦 محصولات فعال»، ادمین لیست این محصولات رو می‌بینه و
برای هر کدوم می‌تونه:
  - سفارش‌گیریش رو غیرفعال/فعال کنه (بدون تغییرِ مهلت یا ظرفیت)
  - مهلت سفارش رو تغییر بده
  - تعداد مجاز (ظرفیت) رو تغییر بده
"""

from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import ADMIN_IDS
from keyboards.products import active_product_panel_keyboard, edit_products_keyboard
from services import product_service, scheduler

logger = logging.getLogger(__name__)
router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class ManageActiveProduct(StatesGroup):
    expires_at = State()
    max_orders = State()


_TIME_HINT = (
    "یکی از این فرمت‌ها رو بفرستید:\n"
    "• «امروز 18:30»\n"
    "• «فردا 09:00»\n"
    "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)"
)


async def _show_products_list(message: Message) -> None:
    products = await product_service.get_live_products()
    if not products:
        await message.answer("در حال حاضر هیچ محصولِ فعالی (پست‌شده و منقضی‌نشده) در گروه وجود ندارد.")
        return
    await message.answer(
        "📦 محصولات فعال برای سفارش در گروه:\nیکی رو انتخاب کن:",
        reply_markup=edit_products_keyboard(products, callback_prefix="active_manage"),
    )


async def _show_panel(target, product_id: int, *, edit: bool) -> None:
    """پنل مدیریت یک محصول رو نمایش می‌ده. target می‌تونه Message یا CallbackQuery.message باشه."""
    product = await product_service.get_product(product_id)
    if product is None:
        await target.answer("این محصول دیگر پیدا نشد.")
        return

    text = (await product_service.format_product_admin(product)) + "\n\nچیکار می‌خوای بکنی؟"
    keyboard = active_product_panel_keyboard(product.id, order_disabled=product.order_disabled)

    if edit:
        try:
            await target.edit_text(text, reply_markup=keyboard)
            return
        except Exception:
            pass
    await target.answer(text, reply_markup=keyboard)


@router.message(F.text == "📦 محصولات فعال")
async def active_products_start(message: Message, state: FSMContext):
    await state.clear()
    await _show_products_list(message)


@router.callback_query(F.data.startswith("active_manage:"))
async def active_manage_open(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    await state.clear()
    await _show_panel(callback.message, product_id, edit=True)
    await callback.answer()


@router.callback_query(F.data == "active_back_list")
async def active_back_to_list(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    products = await product_service.get_live_products()
    if not products:
        await callback.message.edit_text("در حال حاضر هیچ محصولِ فعالی وجود ندارد.")
        await callback.answer()
        return
    await callback.message.edit_text(
        "📦 محصولات فعال برای سفارش در گروه:\nیکی رو انتخاب کن:",
        reply_markup=edit_products_keyboard(products, callback_prefix="active_manage"),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("active_toggle:"))
async def active_toggle_disabled(callback: CallbackQuery):
    product_id = int(callback.data.split(":")[1])
    product = await product_service.get_product(product_id)
    if product is None:
        await callback.answer("این محصول دیگر پیدا نشد.", show_alert=True)
        return

    updated = await product_service.update_product(product_id, order_disabled=not product.order_disabled)

    from handlers.orders import refresh_product_message

    # جواب رو همین اول می‌دیم چون کارِ گروه ممکنه طول بکشه
    await callback.answer("⏳ در حال انجام...")

    note = ""
    try:
        if updated.order_disabled:
            if await product_service.remove_from_group(callback.bot, updated):
                msg = "⛔ محصول غیرفعال و از گروه برداشته شد."
                if product.group_message_id and not product.group_photo_ids and product.images:
                    note = "\nاین پست قدیمیه؛ عکس‌هاش رو خودتون از گروه پاک کنید."
            else:
                await refresh_product_message(callback.bot, product_id)
                msg = "⛔ محصول غیرفعال شد، ولی پست از گروه پاک نشد."
                note = "\nدسترسیِ «حذف پیام» ربات رو چک کنید یا دستی پاکش کنید."
        else:
            if updated.group_message_id:
                await refresh_product_message(callback.bot, product_id)
            elif updated.posted and not product_service.is_expired(updated):
                await product_service.post_to_group(callback.bot, updated)
            msg = "✅ محصول فعال شد."
    except Exception:
        logger.exception("به‌روزرسانی پست محصول #%s در گروه شکست خورد", product_id)
        msg = "⚠️ وضعیت ذخیره شد ولی ارسال به گروه شکست خورد."
        note = "\nیک بار غیرفعال و دوباره فعالش کنید."

    await _show_panel(callback.message, product_id, edit=True)
    await callback.message.answer(msg + note)


@router.callback_query(F.data.startswith("active_expires:"))
async def active_change_expires_start(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    await state.update_data(product_id=product_id)
    await state.set_state(ManageActiveProduct.expires_at)
    await callback.message.answer(
        "مهلت جدیدِ ثبت سفارش رو بفرست:\n" + _TIME_HINT + "\n\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )
    await callback.answer()


@router.message(ManageActiveProduct.expires_at)
async def active_change_expires_save(message: Message, state: FSMContext):
    data = await state.get_data()
    product_id = data["product_id"]
    product = await product_service.get_product(product_id)
    if product is None:
        await state.clear()
        await message.answer("این محصول دیگر پیدا نشد.")
        return

    text = message.text.strip()
    if text == "-":
        base = product.scheduled_at or scheduler.now_local()
        if base.tzinfo is None:
            base = base.replace(tzinfo=scheduler.IRAN_TZ)
        expires_at = scheduler.default_expires_at(base)
    else:
        expires_at = scheduler.parse_scheduled_time(text)
        if expires_at is None:
            await message.answer("فرمت زمان قابل تشخیص نبود 🤔\n" + _TIME_HINT)
            return
        if expires_at < scheduler.now_local():
            await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
            return

    if product.scheduled_at:
        scheduled_at = product.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=scheduler.IRAN_TZ)
        if expires_at <= scheduled_at:
            await message.answer(
                "مهلت سفارش باید بعد از زمان پست در گروه باشه. "
                f"زمان پست: {scheduled_at.strftime('%Y-%m-%d %H:%M')}"
            )
            return

    updated = await product_service.update_product(product_id, expires_at=expires_at.replace(tzinfo=None))

    if expires_at > scheduler.now_local():
        scheduler.schedule_product_expire(message.bot, product_id, expires_at)

    from handlers.orders import refresh_product_message

    await refresh_product_message(message.bot, product_id)

    await state.clear()
    await message.answer(f"✅ مهلت سفارش تا {expires_at.strftime('%Y-%m-%d %H:%M')} به‌روز شد.")
    await _show_panel(message, product_id, edit=False)


@router.callback_query(F.data.startswith("active_capacity:"))
async def active_change_capacity_start(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    await state.update_data(product_id=product_id)
    await state.set_state(ManageActiveProduct.max_orders)
    await callback.message.answer(
        "تعداد مجاز جدید رو به‌صورت عدد بفرست (مثلاً 20)، یا برای نامحدود‌کردن «-» بفرست.\n"
        "(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )
    await callback.answer()


@router.message(ManageActiveProduct.max_orders)
async def active_change_capacity_save(message: Message, state: FSMContext):
    data = await state.get_data()
    product_id = data["product_id"]
    text = message.text.strip()

    if text == "-":
        max_orders = None
    else:
        try:
            max_orders = int(text)
            if max_orders < 1:
                raise ValueError
        except ValueError:
            await message.answer("لطفاً یک عدد صحیحِ بزرگ‌تر از صفر بفرست، یا برای نامحدود «-» بفرست.")
            return

    product = await product_service.update_product(product_id, max_orders=max_orders)
    if product is None:
        await state.clear()
        await message.answer("این محصول دیگر پیدا نشد.")
        return

    from handlers.orders import refresh_product_message

    await refresh_product_message(message.bot, product_id)

    await state.clear()
    cap_text = f"{max_orders} نفر" if max_orders else "نامحدود"
    await message.answer(f"✅ تعداد مجاز به {cap_text} به‌روز شد.")
    await _show_panel(message, product_id, edit=False)
