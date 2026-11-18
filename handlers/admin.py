from aiogram import Router, F
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import ADMIN_IDS

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی - این جلوی نشتِ فلوهای مدیریتی داخل گروه رو می‌گیره
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")


@router.message(F.text == "➕ افزودن محصول")
async def add_product_start(message: Message, state: FSMContext):
    # ایمپورت داخل تابع برای جلوگیری از import چرخشی با ماژول products
    from handlers.products import AddProduct
    from services import rate_service

    rates = await rate_service.get_all_rates()
    await message.answer(
        "⚠️ یادت نره! قبل از قیمت‌گذاری، نرخ ارزها رو چک کن:\n\n"
        + rate_service.format_rates_message(rates)
    )

    await state.clear()
    await state.set_state(AddProduct.title)
    await message.answer(
        "عنوان محصول رو وارد کنید:\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)"
    )


@router.message(F.text == "✏️ ویرایش محصول")
async def edit_product_start(message: Message, state: FSMContext):
    from handlers.products import EditProduct
    from keyboards.products import edit_products_keyboard
    from services import product_service

    products = await product_service.get_listed_products()
    if not products:
        await message.answer("هنوز هیچ محصولی ثبت نشده است.")
        return

    await state.clear()
    await state.set_state(EditProduct.select)
    await message.answer(
        "محصولی که می‌خوای ویرایش کنی رو انتخاب کن:\n(هر زمان خواستید /cancel رو بزنید تا لغو بشه)",
        reply_markup=edit_products_keyboard(products),
    )


@router.message(F.text == "📦 لیست محصولات")
async def list_products(message: Message):
    from services import product_service

    products = await product_service.get_listed_products()
    if not products:
        await message.answer("هنوز هیچ محصولی ثبت نشده است.")
        return

    lines = []
    for p in products:
        line = f"{p.title} - {p.price:,.0f} {p.currency}"
        if p.expires_at:
            line += f" | مهلت تا {p.expires_at.strftime('%Y-%m-%d %H:%M')}"
        lines.append(line)
    await message.answer("📦 لیست محصولات:\n\n" + "\n".join(lines))