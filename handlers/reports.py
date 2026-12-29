from utils import IRAN_TZ
from datetime import datetime

from aiogram import F, Router
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from config import ADMIN_IDS
from keyboards.reports import report_currency_keyboard, reports_menu_keyboard
from services import report_service

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


@router.message(F.text == "📊 گزارش‌گیری")
async def reports_menu(message: Message):
    await message.answer(
        "کدوم گزارش رو می‌خوای؟", reply_markup=reports_menu_keyboard()
    )


@router.callback_query(F.data == "report:full_excel")
async def send_full_excel(callback: CallbackQuery):
    """همون فایلِ اکسلِ دوره‌ای (۳ شیتِ اصلی + شیت‌های مرجع) رو همین الان برای خودِ ادمین می‌فرسته."""
    from services import excel_backup

    await callback.answer("⏳ در حال ساخت فایل...")
    await excel_backup.send_excel_backup(callback.bot, chat_id=callback.from_user.id, record=False)


@router.callback_query(F.data == "report:orders")
async def send_orders_report(callback: CallbackQuery):
    await callback.answer("⏳ در حال ساخت فایل...")
    rows = await report_service.get_invoices_report_rows()
    if not rows:
        await callback.message.answer("هنوز هیچ فاکتوری ثبت نشده است.")
        return

    buf = report_service.build_orders_report_excel(rows)
    filename = f"orders_report_{datetime.now(IRAN_TZ).strftime('%Y%m%d_%H%M')}.xlsx"
    await callback.message.answer_document(
        BufferedInputFile(buf.read(), filename=filename),
        caption="🧾 گزارش سفارش‌ها",
    )


@router.callback_query(F.data == "report:monthly_net")
async def send_monthly_net_report(callback: CallbackQuery):
    await callback.answer("⏳ در حال ساخت فایل...")
    rows = await report_service.get_monthly_net_sales()
    if not rows:
        await callback.message.answer("هنوز هیچ فروش فاکتورشده‌ای ثبت نشده است.")
        return

    buf = report_service.build_monthly_net_sales_excel(rows)
    filename = f"monthly_net_sales_{datetime.now(IRAN_TZ).strftime('%Y%m%d_%H%M')}.xlsx"
    await callback.message.answer_document(
        BufferedInputFile(buf.read(), filename=filename),
        caption="💰 گزارش مبلغ خالص فروش ماهانه",
    )


@router.callback_query(F.data == "report:by_currency")
async def choose_currency(callback: CallbackQuery):
    await callback.message.answer(
        "واحد ارزی مورد نظر رو انتخاب کن:", reply_markup=report_currency_keyboard()
    )
    await callback.answer()


@router.callback_query(F.data.startswith("report_currency:"))
async def send_currency_report(callback: CallbackQuery):
    currency = callback.data.split(":", 1)[1]
    await callback.answer("⏳ در حال ساخت فایل...")
    rows = await report_service.get_monthly_sales_by_currency(currency)
    if not rows:
        await callback.message.answer(f"هنوز هیچ فروشی برای واحد «{currency}» ثبت نشده است.")
        return

    buf = report_service.build_currency_sales_excel(currency, rows)
    filename = f"sales_{currency}_{datetime.now(IRAN_TZ).strftime('%Y%m%d_%H%M')}.xlsx"
    await callback.message.answer_document(
        BufferedInputFile(buf.read(), filename=filename),
        caption=f"💱 گزارش فروش ماهانه بر اساس {currency}",
    )
