"""
سرویس گزارش‌گیری برای ادمین‌ها.

مبنای همه‌ی گزارش‌ها، سفارش‌های «فعال» (status == active) و «فاکتورشده»
(invoiced_amount ست شده) هستن - یعنی سفارش‌های لغوشده یا هنوزفاکتورنشده حساب
نمیشن. چون ستون جداگانه‌ای برای «زمان صدور فاکتور» وجود نداره، از created_at
(زمان ثبت سفارش توسط کاربر) به‌عنوان نزدیک‌ترین معادل استفاده می‌کنیم.
"""

from datetime import datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font
from sqlalchemy import select

from utils import force_text_cells, fmt_tehran, to_tehran

from db import async_session
from models.order import Order
from models.product import Product


# ==================== کوئری‌ها ====================


async def get_invoices_report_rows() -> list[dict]:
    """
    سفارش‌های فاکتورشده رو بر اساس فاکتور (کاربر + آیدی پیام فاکتور) گروه‌بندی
    می‌کنه. هر آیتم خروجی: {date, products, who}
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order, Product)
            .join(Product, Order.product_id == Product.id)
            .where(Order.status == "active", Order.invoiced_amount.isnot(None))
            .order_by(Order.user_id, Order.invoice_message_id, Order.id)
        )
        rows = result.all()

    groups: dict[tuple[int, int | None], dict] = {}
    for order, product in rows:
        key = (order.user_id, order.invoice_message_id)
        group = groups.setdefault(
            key,
            {
                "date": None,
                "titles": [],
                "username": order.username,
                "full_name": order.full_name,
                "user_id": order.user_id,
                "payment_marks": [],
            },
        )
        group["titles"].append(product.title)
        group["payment_marks"].append(order.payment_mark)
        if order.created_at and (group["date"] is None or order.created_at < group["date"]):
            group["date"] = order.created_at

    out = []
    for group in groups.values():
        if group["username"]:
            who = f"@{group['username']}"
        elif group["full_name"]:
            who = group["full_name"]
        else:
            who = str(group["user_id"])

        # پرداخت‌شده فقط وقتی که همه‌ی سفارش‌های این فاکتور رسیدشون تاییدشده باشه
        is_paid = bool(group["payment_marks"]) and all(m == "verified" for m in group["payment_marks"])

        out.append(
            {
                "date": group["date"],
                "products": "، ".join(group["titles"]),
                "who": who,
                "paid": is_paid,
            }
        )

    out.sort(key=lambda r: r["date"] or datetime.min)
    return out


async def get_monthly_net_sales() -> list[tuple[str, float]]:
    """مجموع مبلغ فاکتورشده (تومان) به تفکیک ماه شمسی/میلادی (YYYY-MM بر اساس created_at)."""
    async with async_session() as session:
        result = await session.execute(
            select(Order.created_at, Order.invoiced_amount).where(
                Order.status == "active", Order.invoiced_amount.isnot(None)
            )
        )
        rows = result.all()

    totals: dict[str, float] = {}
    for created_at, amount in rows:
        if created_at is None:
            continue
        key = to_tehran(created_at).strftime("%Y-%m")
        totals[key] = totals.get(key, 0) + (amount or 0)

    return sorted(totals.items())


async def get_monthly_sales_by_currency(currency: str) -> list[tuple[str, float]]:
    """مجموع مبلغ فروش (به واحد ارزیِ خودِ محصول، نه تومان) به تفکیک ماه، برای یک ارز مشخص."""
    async with async_session() as session:
        result = await session.execute(
            select(Order.created_at, Product.price)
            .join(Product, Order.product_id == Product.id)
            .where(
                Order.status == "active",
                Order.invoiced_amount.isnot(None),
                Product.currency == currency,
            )
        )
        rows = result.all()

    totals: dict[str, float] = {}
    for created_at, price in rows:
        if created_at is None:
            continue
        key = to_tehran(created_at).strftime("%Y-%m")
        totals[key] = totals.get(key, 0) + (price or 0)

    return sorted(totals.items())


# ==================== ساخت فایل اکسل ====================


def _style_header(ws) -> None:
    for cell in ws[1]:
        cell.font = Font(bold=True)
        cell.alignment = Alignment(horizontal="center")


def build_orders_report_excel(rows: list[dict]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "گزارش سفارش‌ها"
    ws.append(["تاریخ صدور فاکتور", "عنوان محصولات", "یوزرنیم", "وضعیت پرداخت"])
    _style_header(ws)

    for r in rows:
        date_str = fmt_tehran(r["date"]) if r["date"] else ""
        payment_str = "✅ پرداخت‌شده" if r["paid"] else "❌ پرداخت‌نشده"
        ws.append([date_str, r["products"], r["who"], payment_str])

    ws.column_dimensions["A"].width = 20
    ws.column_dimensions["B"].width = 55
    ws.column_dimensions["C"].width = 25
    ws.column_dimensions["D"].width = 18

    force_text_cells(wb)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def build_debts_excel(rows: list[dict]) -> BytesIO:
    """فایل اکسل بدهی‌ها: یوزرنیم بدهکار | بابت | مبلغ (تومان) + جمع کل."""
    wb = Workbook()
    ws = wb.active
    ws.title = "بدهکاران"
    ws.append(["یوزرنیم بدهکار", "بابت", "مبلغ (تومان)"])
    _style_header(ws)

    grand_total = 0.0
    for r in rows:
        ws.append([r["who"], r["items"], round(r["amount"])])
        ws.cell(row=ws.max_row, column=3).number_format = "#,##0"
        ws.cell(row=ws.max_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
        grand_total += r["amount"]

    ws.append(["جمع کل", "", round(grand_total)])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)
    ws.cell(row=ws.max_row, column=3).number_format = "#,##0"

    ws.column_dimensions["A"].width = 25
    ws.column_dimensions["B"].width = 55
    ws.column_dimensions["C"].width = 20

    force_text_cells(wb)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def build_monthly_net_sales_excel(rows: list[tuple[str, float]]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = "فروش خالص ماهانه"
    ws.append(["ماه", "مبلغ خالص فروش (تومان)"])
    _style_header(ws)

    grand_total = 0.0
    for month, total in rows:
        ws.append([month, round(total)])
        grand_total += total

    ws.append(["جمع کل", round(grand_total)])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)

    ws.column_dimensions["A"].width = 15
    ws.column_dimensions["B"].width = 28

    force_text_cells(wb)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def build_currency_sales_excel(currency: str, rows: list[tuple[str, float]]) -> BytesIO:
    wb = Workbook()
    ws = wb.active
    ws.title = f"فروش {currency}"
    ws.append(["ماه", f"مبلغ فروش ({currency})"])
    _style_header(ws)

    grand_total = 0.0
    for month, total in rows:
        ws.append([month, round(total, 2)])
        grand_total += total

    ws.append(["جمع کل", round(grand_total, 2)])
    for cell in ws[ws.max_row]:
        cell.font = Font(bold=True)

    ws.column_dimensions["A"].width = 15
    ws.column_dimensions["B"].width = 28

    force_text_cells(wb)
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf
