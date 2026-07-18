from aiogram import Router, F, Bot
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from aiogram.types import Message, CallbackQuery, InputMediaPhoto

from config import ADMIN_IDS, GROUP_ID
from keyboards.admin import admin_main_menu
from keyboards.products import images_done_keyboard, yes_no_keyboard, confirm_product_keyboard
from keyboards.orders import order_start_keyboard
from services import product_service

router = Router()
# این روتر فقط برای ادمین‌هاست
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))


class AddProduct(StatesGroup):
    title = State()
    description = State()
    price = State()
    images = State()
    ask_colors = State()
    colors = State()
    ask_sizes = State()
    sizes = State()
    code = State()
    confirm = State()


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
    await state.set_state(AddProduct.price)
    await message.answer("قیمت محصول رو به تومان و فقط با عدد وارد کنید (مثال: 250000):")


# ---------- مرحله قیمت ----------
@router.message(AddProduct.price)
async def get_price(message: Message, state: FSMContext):
    try:
        price = float(message.text.replace(",", "").strip())
    except ValueError:
        await message.answer("لطفا فقط عدد وارد کنید. مثال: 250000")
        return

    await state.update_data(price=price, images=[])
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
        await callback.message.answer("رنگ‌ها رو با کاما (,) از هم جدا کنید. مثال: قرمز, آبی, سبز")
    else:
        await state.update_data(colors=None)
        await _go_ask_sizes(callback.message, state)
    await callback.answer()


@router.message(AddProduct.colors)
async def get_colors(message: Message, state: FSMContext):
    colors = [c.strip() for c in message.text.split(",") if c.strip()]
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
        await callback.message.answer("سایزها رو با کاما (,) از هم جدا کنید. مثال: S, M, L, XL")
    else:
        await state.update_data(sizes=None)
        await _go_ask_code(callback.message, state)
    await callback.answer()


@router.message(AddProduct.sizes)
async def get_sizes(message: Message, state: FSMContext):
    sizes = [s.strip() for s in message.text.split(",") if s.strip()]
    await state.update_data(sizes=sizes)
    await _go_ask_code(message, state)


async def _go_ask_code(message: Message, state: FSMContext):
    await state.set_state(AddProduct.code)
    await message.answer("کد یا شماره محصول رو وارد کنید (اختیاری، برای رد شدن بنویسید -):")


# ---------- کد محصول و پیش‌نمایش نهایی ----------
@router.message(AddProduct.code)
async def get_code(message: Message, state: FSMContext):
    code = None if message.text.strip() == "-" else message.text.strip()
    await state.update_data(code=code)
    await state.set_state(AddProduct.confirm)

    data = await state.get_data()
    preview = _build_preview_text(data)

    media = [InputMediaPhoto(media=file_id) for file_id in data["images"]]
    media[0].caption = preview
    media[0].parse_mode = "HTML"

    await message.answer_media_group(media)
    await message.answer("مشخصات بالا رو بررسی کنید 👆", reply_markup=confirm_product_keyboard())


def _build_preview_text(data: dict) -> str:
    lines = [f"🛍 <b>{data['title']}</b>", ""]
    if data.get("description"):
        lines.append(data["description"])
        lines.append("")
    lines.append(f"💰 قیمت: {data['price']:,.0f} تومان")
    if data.get("code"):
        lines.append(f"🔖 کد محصول: {data['code']}")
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
    data = await state.get_data()

    product = await product_service.create_product(
        title=data["title"],
        description=data.get("description"),
        price=data["price"],
        images=data["images"],
        colors=data.get("colors"),
        sizes=data.get("sizes"),
        code=data.get("code"),
    )

    await _post_product_to_group(callback.bot, product, data)

    await state.clear()
    await callback.message.answer(
        "✅ محصول با موفقیت ثبت و در گروه ارسال شد.", reply_markup=admin_main_menu()
    )
    await callback.answer()


async def _post_product_to_group(bot: Bot, product, data: dict):
    """عکس‌ها رو به صورت آلبوم و بعد یک پیام متنی با دکمه شیشه‌ای «ثبت سفارش» در گروه ارسال می‌کند."""
    media = [InputMediaPhoto(media=file_id) for file_id in data["images"]]
    await bot.send_media_group(GROUP_ID, media)

    caption = _build_preview_text(data) + "\n\nبرای ثبت سفارش روی دکمه زیر بزنید 👇"
    sent = await bot.send_message(GROUP_ID, caption, parse_mode="HTML")

    # چون callback_data به آیدی همین پیام نیاز داره، اول پیام رو می‌فرستیم بعد دکمه رو اضافه می‌کنیم
    await bot.edit_message_reply_markup(
        chat_id=GROUP_ID,
        message_id=sent.message_id,
        reply_markup=order_start_keyboard(product.id, sent.message_id),
    )