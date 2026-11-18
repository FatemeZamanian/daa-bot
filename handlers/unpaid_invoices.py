from aiogram import Router, F
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.context import FSMContext
from datetime import datetime

from aiogram.types import (
    BufferedInputFile,
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)

from config import ADMIN_IDS
from services import order_service, product_service, report_service
from keyboards.admin import admin_main_menu
from utils import parse_amount

router = Router()
# این روتر فقط برای ادمین‌هاست و فقط توی پیوی
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.message.filter(F.chat.type == "private")
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.message.chat.type == "private")


class ApplyPenalty(StatesGroup):
    amount = State()


def _group_key(group: dict) -> str:
    return f"{group['user_id']}:{group['invoice_message_id']}"


def _group_ref(group: dict) -> int:
    """یک شناسه‌ی یکتا و پایدار برای این فاکتور، برای جلوگیری از اشتباه گرفتنِ دو فاکتور مختلف."""
    return min(o.id for o in group["orders"])


def _group_label(group: dict) -> str:
    first = group["orders"][0]
    who = f"@{first.username}" if first.username else (first.full_name or "کاربر ناشناس")
    mark = "❌ " if group.get("rejected") else ""
    return f"{mark}#{_group_ref(group)} — {who} — {group['total']:,.0f} تومان"


def _list_keyboard(groups: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=_group_label(g), callback_data=f"uinv:show:{_group_key(g)}")]
        for g in groups
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _detail_keyboard(group: dict) -> InlineKeyboardMarkup:
    key = _group_key(group)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🚨 اعمال جریمه", callback_data=f"uinv:penalty:{key}")],
            [InlineKeyboardButton(text="🔙 برگشت به لیست", callback_data="uinv:list")],
        ]
    )


async def _detail_text(group: dict) -> str:
    first = group["orders"][0]
    who = f"@{first.username}" if first.username else (first.full_name or "کاربر ناشناس")
    header = f"🧾 <b>فاکتورِ پرداخت‌نشده #{_group_ref(group)}</b>"
    if group.get("rejected"):
        header += "\n❌ رسیدِ این فاکتور رد شده"
    lines = [header, f"👤 {who}", ""]

    for o in group["orders"]:
        product = await product_service.get_product(o.product_id)
        title = product.title if product else "کالا"
        variant = " / ".join(x for x in [o.color, o.size] if x)
        variant_text = f" ({variant})" if variant else ""
        amount = o.invoiced_amount or 0
        lines.append(f"• {title}{variant_text} — {amount:,.0f} تومان")

    total_penalty = sum(o.penalty_amount or 0 for o in group["orders"])
    if total_penalty:
        lines.append(f"• ⚠️ جریمه‌ی قبلی — {total_penalty:,.0f} تومان")

    created = first.created_at.strftime("%Y-%m-%d %H:%M") if first.created_at else "-"
    lines += [
        "",
        f"💰 مبلغ کل: {group['total']:,.0f} تومان",
        f"🕒 تاریخ سفارش: {created}",
    ]
    return "\n".join(lines)


@router.message(F.text == "🧾 فاکتورهای پرداخت‌نشده")
async def list_unpaid_invoices(message: Message):
    groups = await order_service.get_unpaid_invoice_groups()
    if not groups:
        await message.answer("در حال حاضر فاکتورِ پرداخت‌نشده‌ای وجود نداره ✅", reply_markup=admin_main_menu())
        return

    await message.answer(
        f"🧾 {len(groups)} فاکتورِ پرداخت‌نشده (منتظر رسید یا رسیدِ ردشده):\n"
        "برای دیدن جزئیات و اعمال جریمه، روی هرکدوم بزنید.\n"
        "❌ یعنی رسیدِ این فاکتور قبلاً رد شده.",
        reply_markup=_list_keyboard(groups),
    )


def _debtor_label(d: dict) -> str:
    who = f"@{d['username']}" if d["username"] else (d["full_name"] or f"آیدی {d['user_id']}")
    return f"{who} — {d['total']:,.0f} تومان"


def _debtors_keyboard(debtors: list[dict]) -> InlineKeyboardMarkup:
    rows = [
        [InlineKeyboardButton(text=_debtor_label(d), callback_data=f"debt:show:{d['user_id']}")]
        for d in debtors
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _debtors_header(debtors: list[dict]) -> str:
    grand_total = sum(d["total"] for d in debtors)
    return (
        f"💰 {len(debtors)} نفر بدهکار هستن\n"
        f"جمع کل بدهی‌ها: {grand_total:,.0f} تومان\n\n"
        "برای دیدن جزئیات هر نفر روی اسمش بزنید."
    )


@router.message(F.text == "💰 بدهکاران")
async def list_debtors(message: Message):
    debtors = await order_service.get_all_debtors()
    if not debtors:
        await message.answer("در حال حاضر هیچ بدهکاری وجود نداره ✅")
        return
    await message.answer(_debtors_header(debtors), reply_markup=_debtors_keyboard(debtors))

    # بلافاصله بعد از لیست، فایل اکسلِ بدهی‌ها هم فرستاده میشه
    rows = await order_service.get_debt_report_rows()
    buf = report_service.build_debts_excel(rows)
    filename = f"debts_{datetime.now().strftime('%Y%m%d_%H%M')}.xlsx"
    await message.answer_document(
        BufferedInputFile(buf.read(), filename=filename),
        caption="📊 فایل اکسل بدهی‌ها",
    )


@router.callback_query(F.data == "debt:list")
async def back_to_debtors(callback: CallbackQuery):
    debtors = await order_service.get_all_debtors()
    if not debtors:
        await callback.message.edit_text("در حال حاضر هیچ بدهکاری وجود نداره ✅")
        await callback.answer()
        return
    await callback.message.edit_text(_debtors_header(debtors), reply_markup=_debtors_keyboard(debtors))
    await callback.answer()


@router.callback_query(F.data.startswith("debt:show:"))
async def show_debtor(callback: CallbackQuery):
    user_id = int(callback.data.split(":")[2])
    debt = await order_service.get_user_debt(user_id)
    if not debt["invoices"]:
        await callback.answer("این کاربر دیگه بدهی‌ای نداره (شاید همین الان تسویه شد).", show_alert=True)
        return

    first = debt["invoices"][0]["orders"][0]
    who = f"@{first.username}" if first.username else (first.full_name or f"آیدی {user_id}")

    blocks = []
    for group in debt["invoices"]:
        ref = min(o.id for o in group["orders"])
        lines = await order_service.format_invoice_group_lines(group)
        blocks.append(f"🧾 <b>فاکتور #{ref}</b>\n" + "\n".join(lines))

    text = (
        f"💰 <b>بدهی {who}</b>\n\n"
        + "\n\n".join(blocks)
        + f"\n\n━━━━━━━━━━\n💳 <b>جمع کل: {debt['total']:,.0f} تومان</b>"
    )
    kb = InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔙 برگشت به لیست", callback_data="debt:list")]]
    )
    await callback.message.edit_text(text, reply_markup=kb, parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data == "uinv:list")
async def back_to_list(callback: CallbackQuery):
    groups = await order_service.get_unpaid_invoice_groups()
    if not groups:
        await callback.message.edit_text("در حال حاضر فاکتورِ پرداخت‌نشده‌ای وجود نداره ✅")
        await callback.answer()
        return

    await callback.message.edit_text(
        f"🧾 {len(groups)} فاکتورِ پرداخت‌نشده (منتظر رسید یا رسیدِ ردشده):\n"
        "برای دیدن جزئیات و اعمال جریمه، روی هرکدوم بزنید.\n"
        "❌ یعنی رسیدِ این فاکتور قبلاً رد شده.",
        reply_markup=_list_keyboard(groups),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("uinv:show:"))
async def show_invoice_detail(callback: CallbackQuery):
    _, _, user_id, invoice_message_id = callback.data.split(":")
    group = await order_service.get_invoice_group(int(user_id), int(invoice_message_id))
    if group is None:
        await callback.answer("این فاکتور دیگه در دسترس نیست (شاید همین الان پرداخت شد).", show_alert=True)
        return

    await callback.message.edit_text(await _detail_text(group), reply_markup=_detail_keyboard(group), parse_mode="HTML")
    await callback.answer()


@router.callback_query(F.data.startswith("uinv:penalty:"))
async def ask_penalty_amount(callback: CallbackQuery, state: FSMContext):
    _, _, user_id, invoice_message_id = callback.data.split(":")
    group = await order_service.get_invoice_group(int(user_id), int(invoice_message_id))
    if group is None:
        await callback.answer("این فاکتور دیگه در دسترس نیست (شاید همین الان پرداخت شد).", show_alert=True)
        return

    first = group["orders"][0]
    who_label = f"@{first.username}" if first.username else (first.full_name or f"آیدی {user_id}")

    await state.set_state(ApplyPenalty.amount)
    await state.update_data(user_id=int(user_id), invoice_message_id=int(invoice_message_id), who_label=who_label)
    await callback.message.answer(
        f"💰 مبلغ جریمه برای فاکتورِ #{_group_ref(group)} ({who_label}) رو به تومان بفرستید (فقط عدد، مثلاً 50000):"
    )
    await callback.answer()


@router.message(ApplyPenalty.amount)
async def apply_penalty_amount(message: Message, state: FSMContext):
    penalty = parse_amount(message.text, allow_zero=True)
    if penalty is None:
        await message.answer("لطفاً فقط عدد بفرستید (مثلاً 50000).")
        return
    data = await state.get_data()
    await state.clear()

    who = data.get("who_label", f"آیدی {data['user_id']}")

    result = await order_service.apply_penalty_and_resend_invoice(
        data["user_id"], data["invoice_message_id"], penalty, message.bot
    )

    if not result["ok"]:
        reason = result.get("reason")
        if reason == "not_found":
            await message.answer("این فاکتور دیگه پیدا نشد (شاید همین الان پرداخت شد).", reply_markup=admin_main_menu())
        else:
            await message.answer(
                f"⚠️ ارسال فاکتورِ جدید به پیویِ {who} شکست خورد (احتمالاً ربات رو بلاک کرده). "
                "جریمه ثبت نشد و فاکتورِ قبلی دست‌نخورده موند؛ بعد از رفعِ مشکل دوباره امتحان کن.",
                reply_markup=admin_main_menu(),
            )
        return

    await message.answer(
        f"✅ جریمه برای {who} اعمال شد. فاکتورِ قبلی حذف شد و فاکتورِ جدید با مبلغ کلِ "
        f"{result['total']:,.0f} تومان براش ارسال شد.",
        reply_markup=admin_main_menu(),
    )