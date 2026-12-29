from datetime import datetime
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
    edit_fields_keyboard,
    edit_currency_keyboard,
)
from services import product_service, scheduler
from utils import parse_amount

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
    card = State()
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
    price = parse_amount(message.text)
    if price is None:
        await message.answer("لطفا فقط یک عدد مثبت وارد کنید. مثال: 250")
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
        await _ask_card(callback.message, state)
    await callback.answer()


@router.message(AddProduct.sizes)
async def get_sizes(message: Message, state: FSMContext):
    sizes = [s.strip() for s in re.split(r"[-–—]", message.text) if s.strip()]
    await state.update_data(sizes=sizes)
    await _ask_card(message, state)


# ---------- انتخاب کارت واریزی ----------
async def _ask_card(message: Message, state: FSMContext):
    from services import card_service
    from keyboards.cards import card_select_keyboard

    cards = await card_service.get_active_cards()
    if not cards:
        await state.update_data(card_id=None)
        await message.answer(
            "⚠️ هنوز هیچ کارت فعالی ثبت نشده. این محصول فعلاً بدون کارتِ واریزی ساخته میشه؛ "
            "بعداً می‌تونی از «ویرایش محصول» یک کارت براش انتخاب کنی."
        )
        await _show_preview(message, state)
        return

    await state.set_state(AddProduct.card)
    await message.answer(
        "واریزی سفارش‌های این محصول به کدوم کارت انجام بشه؟",
        reply_markup=card_select_keyboard(cards, callback_prefix="product_card"),
    )


@router.callback_query(AddProduct.card, F.data.startswith("product_card:"))
async def get_product_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    await state.update_data(card_id=card_id)
    await callback.answer()
    await _show_preview(callback.message, state)


# ---------- پیش‌نمایش نهایی ----------
async def _show_preview(message: Message, state: FSMContext):
    await state.set_state(AddProduct.confirm)

    data = await state.get_data()

    card_line = None
    if data.get("card_id"):
        from services import card_service

        card = await card_service.get_card(data["card_id"])
        if card:
            card_line = f"💳 کارت واریزی: {card.title} ({card.card_number})"

    preview = _build_preview_text(data, card_line)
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


def _build_preview_text(data: dict, card_line: str | None = None) -> str:
    lines = [f"🛍 <b>{data['title']}</b>", ""]
    if data.get("description"):
        lines.append(data["description"])
        lines.append("")
    lines.append(f"💰 قیمت: {data['price']:,.0f} {data['currency']}")
    lines.append(f"👥 ظرفیت سفارش: {data['max_orders']} نفر")
    if card_line:
        lines.append(card_line)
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
        "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)\n\n"
        f"یا اگه فرقی نمی‌کنه، بنویسید «-» تا خودکار {scheduler.DEFAULT_POST_DELAY_MINUTES} دقیقه‌ی دیگه پست بشه."
    )
    await callback.answer()


# ---------- زمان‌بندی ارسال در گروه ----------
@router.message(AddProduct.schedule_time)
async def get_schedule_time(message: Message, state: FSMContext):
    text = message.text.strip()

    if text == "-":
        target = scheduler.default_scheduled_at()
    else:
        target = scheduler.parse_scheduled_time(text)

        if target is None:
            await message.answer(
                "فرمت زمان قابل تشخیص نبود 🤔 یکی از این‌ها رو امتحان کنید:\n"
                "«امروز 18:30» یا «فردا 09:00» یا «2026-07-30 18:30»\n"
                "یا برای زمان پیش‌فرض «-» بفرستید."
            )
            return

        if target < scheduler.now_local():
            await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
            return

    await state.update_data(scheduled_at=target.isoformat())
    await state.set_state(AddProduct.expire_time)
    await message.answer(
        "مهلت ثبت سفارش تا کی باشه؟ (بعد از این زمان دیگه کسی نمی‌تونه سفارش بده)\n"
        "یکی از این فرمت‌ها رو بفرستید:\n"
        "• «امروز 18:30»\n"
        "• «فردا 09:00»\n"
        "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)\n\n"
        f"یا اگه فرقی نمی‌کنه، بنویسید «-» تا خودکار {scheduler.DEFAULT_EXPIRE_DELAY_HOURS} ساعت بعد از زمان پست منقضی بشه."
    )


# ---------- مهلت ثبت سفارش ----------
@router.message(AddProduct.expire_time)
async def get_expire_time(message: Message, state: FSMContext):
    data = await state.get_data()
    scheduled_at = datetime.fromisoformat(data["scheduled_at"])
    text = message.text.strip()

    if text == "-":
        expires_at = scheduler.default_expires_at(scheduled_at)
    else:
        expires_at = scheduler.parse_scheduled_time(text)

        if expires_at is None:
            await message.answer(
                "فرمت زمان قابل تشخیص نبود 🤔 یکی از این‌ها رو امتحان کنید:\n"
                "«امروز 18:30» یا «فردا 09:00» یا «2026-07-30 18:30»\n"
                "یا برای زمان پیش‌فرض «-» بفرستید."
            )
            return

        if expires_at < scheduler.now_local():
            await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
            return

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
        card_id=data.get("card_id"),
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


# ==================== ویرایش محصول ====================

class EditProduct(StatesGroup):
    select = State()
    menu = State()
    title = State()
    description = State()
    currency = State()
    price = State()
    max_orders = State()
    colors = State()
    sizes = State()
    card = State()
    expires_at = State()
    scheduled_at = State()


_TIME_HINT = (
    "یکی از این فرمت‌ها رو بفرستید:\n"
    "• «امروز 18:30»\n"
    "• «فردا 09:00»\n"
    "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)\n"
    "یا برای زمان پیش‌فرض «-» بفرستید."
)


async def _show_edit_menu(message: Message, state: FSMContext, product_id: int) -> None:
    product = await product_service.get_product(product_id)
    if product is None:
        await state.clear()
        await message.answer("محصول پیدا نشد.", reply_markup=admin_main_menu())
        return

    await state.set_state(EditProduct.menu)
    await state.update_data(product_id=product_id)
    await message.answer(
        (await product_service.format_product_admin(product))
        + "\n\nکدوم بخش رو می‌خوای ویرایش کنی؟",
        reply_markup=edit_fields_keyboard(product.id, posted=product.posted),
    )


async def _after_product_update(bot, product) -> None:
    """بعد از ویرایش: زمان‌بندی‌ها و پیام گروه را همگام می‌کند."""
    if product.expires_at:
        expires_at = product.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=scheduler.IRAN_TZ)
        if expires_at > scheduler.now_local():
            scheduler.schedule_product_expire(bot, product.id, expires_at)

    if not product.posted and product.scheduled_at:
        scheduled_at = product.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=scheduler.IRAN_TZ)
        scheduler.schedule_product_post(bot, product.id, scheduled_at)

    if product.posted:
        from handlers.orders import refresh_product_message

        await refresh_product_message(bot, product.id)


@router.callback_query(EditProduct.select, F.data.startswith("edit_product:"))
async def edit_product_pick(callback: CallbackQuery, state: FSMContext):
    product_id = int(callback.data.split(":")[1])
    product = await product_service.get_product(product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return

    await callback.answer()
    await _show_edit_menu(callback.message, state, product_id)


@router.callback_query(EditProduct.menu, F.data == "edit_done")
async def edit_product_done(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.answer("ویرایش تمام شد ✅", reply_markup=admin_main_menu())
    await callback.answer()


@router.callback_query(EditProduct.menu, F.data.startswith("edit_field:"))
async def edit_field_pick(callback: CallbackQuery, state: FSMContext):
    _, product_id_str, field = callback.data.split(":", 2)
    product_id = int(product_id_str)
    product = await product_service.get_product(product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return

    await state.update_data(product_id=product_id)

    prompts = {
        "title": ("عنوان جدید رو وارد کنید:", EditProduct.title),
        "description": ("توضیحات جدید رو وارد کنید (برای حذف بنویسید -):", EditProduct.description),
        "price": (f"قیمت جدید رو به «{product.currency}» فقط با عدد وارد کنید:", EditProduct.price),
        "max_orders": ("ظرفیت جدید سفارش (عدد صحیح بزرگ‌تر از صفر):", EditProduct.max_orders),
        "colors": (
            "رنگ‌ها رو با خط تیره (-) جدا کنید. مثال: قرمز-آبی\nبرای حذف رنگ‌بندی بنویسید -",
            EditProduct.colors,
        ),
        "sizes": (
            "سایزها رو با خط تیره (-) جدا کنید. مثال: S-M-L\nبرای حذف سایزبندی بنویسید -",
            EditProduct.sizes,
        ),
        "expires_at": (
            "مهلت جدید ثبت سفارش تا کی باشه؟\n" + _TIME_HINT,
            EditProduct.expires_at,
        ),
        "scheduled_at": (
            "زمان جدید پست در گروه؟\n" + _TIME_HINT,
            EditProduct.scheduled_at,
        ),
    }

    if field == "currency":
        await state.set_state(EditProduct.currency)
        await callback.message.answer(
            "واحد ارزی جدید رو انتخاب کنید:",
            reply_markup=edit_currency_keyboard(product_id),
        )
        await callback.answer()
        return

    if field == "card":
        from services import card_service
        from keyboards.cards import card_select_keyboard

        cards = await card_service.get_active_cards()
        if not cards:
            await callback.answer("هیچ کارت فعالی برای انتخاب وجود نداره.", show_alert=True)
            return
        await state.set_state(EditProduct.card)
        await callback.message.answer(
            "کارت جدید واریزی این محصول رو انتخاب کنید:",
            reply_markup=card_select_keyboard(cards, callback_prefix="edit_product_card"),
        )
        await callback.answer()
        return

    if field == "scheduled_at" and product.posted:
        await callback.answer("این محصول قبلاً پست شده؛ زمان پست قابل تغییر نیست.", show_alert=True)
        return

    if field not in prompts:
        await callback.answer("فیلد نامعتبر.", show_alert=True)
        return

    text, new_state = prompts[field]
    await state.set_state(new_state)
    await callback.message.answer(text)
    await callback.answer()


@router.message(EditProduct.title)
async def edit_title(message: Message, state: FSMContext):
    data = await state.get_data()
    product = await product_service.update_product(data["product_id"], title=message.text.strip())
    await _after_product_update(message.bot, product)
    await message.answer("✅ عنوان به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.description)
async def edit_description(message: Message, state: FSMContext):
    data = await state.get_data()
    description = None if message.text.strip() == "-" else message.text
    product = await product_service.update_product(data["product_id"], description=description)
    await _after_product_update(message.bot, product)
    await message.answer("✅ توضیحات به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.callback_query(EditProduct.currency, F.data.startswith("edit_currency:"))
async def edit_currency(callback: CallbackQuery, state: FSMContext):
    _, product_id_str, currency = callback.data.split(":", 2)
    product_id = int(product_id_str)
    product = await product_service.update_product(product_id, currency=currency)
    await _after_product_update(callback.bot, product)
    await callback.message.answer(f"✅ واحد ارز به «{currency}» تغییر کرد.")
    await callback.answer()
    await _show_edit_menu(callback.message, state, product_id)


@router.callback_query(EditProduct.card, F.data.startswith("edit_product_card:"))
async def edit_product_card(callback: CallbackQuery, state: FSMContext):
    card_id = int(callback.data.split(":")[1])
    data = await state.get_data()
    product_id = data["product_id"]
    product = await product_service.update_product(product_id, card_id=card_id)
    await _after_product_update(callback.bot, product)
    await callback.message.answer("✅ کارت واریزی این محصول به‌روز شد.")
    await callback.answer()
    await _show_edit_menu(callback.message, state, product_id)


@router.message(EditProduct.price)
async def edit_price(message: Message, state: FSMContext):
    price = parse_amount(message.text)
    if price is None:
        await message.answer("لطفا فقط یک عدد مثبت وارد کنید. مثال: 250")
        return

    data = await state.get_data()
    product = await product_service.update_product(data["product_id"], price=price)
    await _after_product_update(message.bot, product)
    await message.answer("✅ قیمت به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.max_orders)
async def edit_max_orders(message: Message, state: FSMContext):
    try:
        max_orders = int(message.text.strip())
        if max_orders < 1:
            raise ValueError
    except ValueError:
        await message.answer("لطفاً یک عدد صحیحِ بزرگ‌تر از صفر وارد کنید. مثال: 10")
        return

    data = await state.get_data()
    product = await product_service.update_product(data["product_id"], max_orders=max_orders)
    await _after_product_update(message.bot, product)
    await message.answer("✅ ظرفیت به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.colors)
async def edit_colors(message: Message, state: FSMContext):
    data = await state.get_data()
    text = message.text.strip()
    colors = None if text == "-" else [c.strip() for c in re.split(r"[-–—]", text) if c.strip()]
    if text != "-" and not colors:
        await message.answer("حداقل یک رنگ وارد کنید یا برای حذف بنویسید -")
        return
    product = await product_service.update_product(data["product_id"], colors=colors)
    await _after_product_update(message.bot, product)
    await message.answer("✅ رنگ‌بندی به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.sizes)
async def edit_sizes(message: Message, state: FSMContext):
    data = await state.get_data()
    text = message.text.strip()
    sizes = None if text == "-" else [s.strip() for s in re.split(r"[-–—]", text) if s.strip()]
    if text != "-" and not sizes:
        await message.answer("حداقل یک سایز وارد کنید یا برای حذف بنویسید -")
        return
    product = await product_service.update_product(data["product_id"], sizes=sizes)
    await _after_product_update(message.bot, product)
    await message.answer("✅ سایزبندی به‌روز شد.")
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.expires_at)
async def edit_expires_at(message: Message, state: FSMContext):
    data = await state.get_data()
    product = await product_service.get_product(data["product_id"])
    if product is None:
        await state.clear()
        await message.answer("محصول پیدا نشد.", reply_markup=admin_main_menu())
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

    product = await product_service.update_product(
        data["product_id"],
        expires_at=expires_at.replace(tzinfo=None),
    )
    await _after_product_update(message.bot, product)
    await message.answer(
        f"✅ مهلت سفارش تا {expires_at.strftime('%Y-%m-%d %H:%M')} به‌روز شد."
        + (" دکمه‌های سفارش هم دوباره فعال شدن." if product.posted else "")
    )
    await _show_edit_menu(message, state, data["product_id"])


@router.message(EditProduct.scheduled_at)
async def edit_scheduled_at(message: Message, state: FSMContext):
    text = message.text.strip()
    if text == "-":
        scheduled_at = scheduler.default_scheduled_at()
    else:
        scheduled_at = scheduler.parse_scheduled_time(text)
        if scheduled_at is None:
            await message.answer("فرمت زمان قابل تشخیص نبود 🤔\n" + _TIME_HINT)
            return

        if scheduled_at < scheduler.now_local():
            await message.answer("این زمان گذشته. یه زمان در آینده بفرستید.")
            return

    data = await state.get_data()
    product = await product_service.get_product(data["product_id"])
    if product is None:
        await state.clear()
        await message.answer("محصول پیدا نشد.", reply_markup=admin_main_menu())
        return

    if product.posted:
        await message.answer("این محصول قبلاً پست شده؛ زمان پست قابل تغییر نیست.")
        await _show_edit_menu(message, state, data["product_id"])
        return

    if product.expires_at:
        expires_at = product.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=scheduler.IRAN_TZ)
        if scheduled_at >= expires_at:
            await message.answer(
                "زمان پست باید قبل از مهلت سفارش باشه. "
                f"مهلت فعلی: {expires_at.strftime('%Y-%m-%d %H:%M')}"
            )
            return

    product = await product_service.update_product(
        data["product_id"],
        scheduled_at=scheduled_at.replace(tzinfo=None),
    )
    await _after_product_update(message.bot, product)
    await message.answer(f"✅ زمان پست به {scheduled_at.strftime('%Y-%m-%d %H:%M')} تغییر کرد.")
    await _show_edit_menu(message, state, data["product_id"])