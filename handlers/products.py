import re

from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery

from config import ADMIN_IDS
from keyboards.admin import admin_main_menu
from keyboards.products import (
    images_done_keyboard,
    yes_no_keyboard,
    confirm_product_keyboard,
    currency_select_keyboard,
)
from services import product_service, scheduler

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی - این جلوی نشتِ فلوی افزودن محصول داخل گروه رو می‌گیره
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class AddProduct(StatesGroup):
    title = State()
    description = State()
    currency = State()
    price = State()
    max_orders = State()
    images = State()
    ask_colors = State()
    colors = State()
    ask_sizes = State()
    sizes = State()
    confirm = State()
    schedule_time = State()
    expire_time = State()


# ---------- مرحله عنوان ----------
@router.message(AddProduct.title)
async def get_title(message: Message, state: FSMContext):
    await state.update_data(title=message.text)
    await state.set_state(AddProduct.description)
    await message.answer("توضیحات محصول رو وارد کنید (در صورت نداشتن بنویسید -):")


# ---------- مرحله توضیحات ----------
@router.message(AddProduct.description)
async def get_description(message: Message, state: FSMContext):
    description = None if message.text.strip() == "-" else message.text
    await state.update_data(description=description)
    await state.set_state(AddProduct.currency)
    await message.answer("واحد ارزی قیمت این محصول رو انتخاب کنید:", reply_markup=currency_select_keyboard())


# ---------- مرحله واحد ارزی ----------
@router.callback_query(AddProduct.currency, F.data.startswith("currency:"))
async def get_currency(callback: CallbackQuery, state: FSMContext):
    currency = callback.data.split(":", 1)[1]
    await state.update_data(currency=currency)
    await state.set_state(AddProduct.price)
    await callback.message.answer(f"قیمت محصول رو به «{currency}» و فقط با عدد وارد کنید (مثال: 250):")
    await callback.answer()


# ---------- مرحله قیمت ----------
@router.message(AddProduct.price)
async def get_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "").strip())
    except ValueError:
        await message.answer("لطفا فقط عدد وارد کنید. مثال: 250")
        return

    await state.update_data(price=price)
    await state.set_state(AddProduct.max_orders)
    await message.answer("حداکثر تعداد نفراتی که می‌تونن این محصول رو سفارش بدن چقدره؟")


# ---------- مرحله ظرفیت سفارش ----------
@router.message(AddProduct.max_orders)
async def get_max_orders(message: Message, state: FSMContext):
    try:
        max_orders = int(message.text.strip())
        if max_orders < 1:
            raise ValueError
    except ValueError:
        await message.answer("لطفاً یک عدد صحیحِ بزرگ‌تر از صفر وارد کنید. مثال: 10")
        return

    await state.update_data(max_orders=max_orders, images=[])
    await state.set_state(AddProduct.images)
    await message.answer(
        "حالا عکس‌های محصول رو ارسال کنید (می‌تونید چند عکس پشت سر هم بفرستید).\n"
        "بعد از اتمام روی دکمه پایین بزنید 👇",
        reply_markup=images_done_keyboard(),
    )


# ---------- مرحله عکس‌ها ----------
@router.message(AddProduct.images, F.photo)
async def get_images(message: Message, state: FSMContext):
    data = await state.get_data()
    images = data.get("images", [])
    images.append(message.photo[-1].file_id)
    await state.update_data(images=images)
    await message.answer(
        f"عکس دریافت شد ✅ (تعداد فعلی: {len(images)})",
        reply_markup=images_done_keyboard(),
    )


@router.message(AddProduct.images)
async def images_wrong_type(message: Message):
    await message.answer("لطفا عکس ارسال کنید یا روی دکمه «پایان ارسال عکس‌ها» بزنید.")


@router.callback_query(AddProduct.images, F.data == "images_done")
async def images_done(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    if not data.get("images"):
        await callback.answer("حداقل باید یک عکس ارسال کنید.", show_alert=True)
        return

    await state.set_state(AddProduct.ask_colors)
    await callback.message.answer(
        "آیا این محصول رنگ‌بندی داره؟",
        reply_markup=yes_no_keyboard("has_colors"),
    )
    await callback.answer()


# ---------- رنگ‌بندی (اختیاری) ----------
@router.callback_query(AddProduct.ask_colors, F.data.startswith("has_colors:"))
async def ask_colors(callback: CallbackQuery, state: FSMContext):
    answer = callback.data.split(":")[1]
    if answer == "yes":
        await state.set_state(AddProduct.colors)
        await callback.message.answer("رنگ‌ها رو با خط تیره (-) از هم جدا کنید. مثال: قرمز-آبی-سبز")
    else:
        await state.update_data(colors=None)
        await _go_ask_sizes(callback.message, state)
    await callback.answer()


@router.message(AddProduct.colors)
async def get_colors(message: Message, state: FSMContext):
    colors = [c.strip() for c in re.split(r"[-–—]", message.text) if c.strip()]
    await state.update_data(colors=colors)
    await _go_ask_sizes(message, state)


async def _go_ask_sizes(message: Message, state: FSMContext):
    await state.set_state(AddProduct.ask_sizes)
    await message.answer(
        "آیا این محصول سایزبندی داره؟",
        reply_markup=yes_no_keyboard("has_sizes"),
    )


# ---------- سایزبندی (اختیاری) ----------
@router.callback_query(AddProduct.ask_sizes, F.data.startswith("has_sizes:"))
async def ask_sizes(callback: CallbackQuery, state: FSMContext):
    answer = callback.data.split(":")[1]
    if answer == "yes":
        await state.set_state(AddProduct.sizes)
        await callback.message.answer("سایزها رو با خط تیره (-) از هم جدا کنید. مثال: S-M-L-XL")
    else:
        await state.update_data(sizes=None)
        await _show_preview(callback.message, state)
    await callback.answer()


@router.message(AddProduct.sizes)
async def get_sizes(message: Message, state: FSMContext):
    sizes = [s.strip() for s in re.split(r"[-–—]", message.text) if s.strip()]
    await state.update_data(sizes=sizes)
    await _show_preview(message, state)


# ---------- پیش‌نمایش نهایی ----------
async def _show_preview(message: Message, state: FSMContext):
    await state.set_state(AddProduct.confirm)

    data = await state.get_data()
    preview = _build_preview_text(data)
    images = data["images"]

    if len(images) == 1:
        await message.answer_photo(images[0], caption=preview, parse_mode="HTML")
    else:
        # sendMediaGroup فقط با ۲ تا ۱۰ آیتم کار می‌کنه
        from aiogram.types import InputMediaPhoto

        media = [InputMediaPhoto(media=images[0], caption=preview, parse_mode="HTML")]
        media += [InputMediaPhoto(media=file_id) for file_id in images[1:]]
        await message.answer_media_group(media)

    await message.answer("مشخصات بالا رو بررسی کنید 👆", reply_markup=confirm_product_keyboard())


def _build_preview_text(data: dict) -> str:
    lines = [f"🛍 <b>{data['title']}</b>", ""]
    if data.get("description"):
        lines.append(data["description"])
        lines.append("")
    lines.append(f"💰 قیمت: {data['price']:,.0f} {data['currency']}")
    lines.append(f"👥 ظرفیت سفارش: {data['max_orders']} نفر")
    if data.get("colors"):
        lines.append(f"🎨 رنگ‌بندی: {', '.join(data['colors'])}")
    if data.get("sizes"):
        lines.append(f"📏 سایزبندی: {', '.join(data['sizes'])}")
    return "\n".join(lines)


@router.callback_query(AddProduct.confirm, F.data == "product_cancel")
async def cancel_product(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("افزودن محصول لغو شد. ❌", reply_markup=admin_main_menu())
    await callback.answer()


@router.callback_query(AddProduct.confirm, F.data == "product_confirm")
async def confirm_product(callback: CallbackQuery, state: FSMContext):
    await state.set_state(AddProduct.schedule_time)
    await callback.message.answer(
        "چه زمانی این محصول توی گروه پست بشه؟ یکی از این فرمت‌ها رو بفرستید:\n"
        "• «امروز 18:30»\n"
        "• «فردا 09:00»\n"
        "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)"
    )
    await callback.answer()


# ---------- زمان‌بندی ارسال در گروه ----------
@router.message(AddProduct.schedule_time)
async def get_schedule_time(message: Message, state: FSMContext):
    target = scheduler.parse_scheduled_time(message.text)

    if target is None:
        await message.answer(
            "فرمت زمان قابل تشخیص نبود 🤔 یکی از این‌ها رو امتحان کنید:\n"
            "«امروز 18:30» یا «فردا 09:00» یا «2026-07-30 18:30»"
        )
        return

    if target < scheduler.now_local():
        await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
        return

    await state.update_data(scheduled_at=target)
    await state.set_state(AddProduct.expire_time)
    await message.answer(
        "مهلت ثبت سفارش تا کی باشه؟ (بعد از این زمان دیگه کسی نمی‌تونه سفارش بده)\n"
        "یکی از این فرمت‌ها رو بفرستید:\n"
        "• «امروز 18:30»\n"
        "• «فردا 09:00»\n"
        "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)"
    )


# ---------- مهلت ثبت سفارش ----------
@router.message(AddProduct.expire_time)
async def get_expire_time(message: Message, state: FSMContext):
    expires_at = scheduler.parse_scheduled_time(message.text)

    if expires_at is None:
        await message.answer(
            "فرمت زمان قابل تشخیص نبود 🤔 یکی از این‌ها رو امتحان کنید:\n"
            "«امروز 18:30» یا «فردا 09:00» یا «2026-07-30 18:30»"
        )
        return

    if expires_at < scheduler.now_local():
        await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
        return

    data = await state.get_data()
    scheduled_at = data["scheduled_at"]
    if expires_at <= scheduled_at:
        await message.answer(
            "مهلت سفارش باید بعد از زمان پست در گروه باشه. "
            f"زمان پست: {scheduled_at.strftime('%Y-%m-%d %H:%M')}"
        )
        return

    product = await product_service.create_product(
        title=data["title"],
        description=data.get("description"),
        price=data["price"],
        currency=data["currency"],
        max_orders=data["max_orders"],
        images=data["images"],
        colors=data.get("colors"),
        sizes=data.get("sizes"),
        scheduled_at=scheduled_at.replace(tzinfo=None),
        expires_at=expires_at.replace(tzinfo=None),
    )

    scheduler.schedule_product_post(message.bot, product.id, scheduled_at)
    scheduler.schedule_product_expire(message.bot, product.id, expires_at)

    await state.clear()
    await message.answer(
        f"✅ محصول ثبت شد.\n"
        f"📌 پست در گروه: {scheduled_at.strftime('%Y-%m-%d %H:%M')}\n"
        f"⏰ مهلت سفارش تا: {expires_at.strftime('%Y-%m-%d %H:%M')}",
        reply_markup=admin_main_menu(),
    )
