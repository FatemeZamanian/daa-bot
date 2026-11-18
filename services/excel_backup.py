"""
گزارشِ اکسلِ دوره‌ای (خوانا برای انسان) که هر چند ساعت یک‌بار (پیش‌فرض ۳ ساعت) به یک کانال فرستاده میشه.

سه شیتِ اصلیِ فایل (به همین ترتیب):
  ۱) «سفارش‌های جاری»          : همه‌ی سفارش‌های فعال + وضعیتِ فاکتورشون (صادر شده / پرداخت شده)
  ۲) «فاکتورهای پرداخت‌نشده»   : فاکتورهای صادرشده‌ای که هنوز رسیدشون تایید نشده، مرتب‌شده بر اساس یوزرنیم
  ۳) «بدهکاران»                : هر بدهکار یک ردیف + جمعِ کلِ بدهی (و جمعِ همه‌ی بدهی‌ها آخرِ شیت)
و (اگه EXCEL_BACKUP_EXTRA_SHEETS=1 باشه، پیش‌فرض) شیت‌های مرجع: همه‌ی فاکتورها، همه‌ی سفارش‌ها
(با لغوشده‌ها)، کاربران، محصولات و تنظیمات؛ تا ادمین بدونِ هیچ ابزاری بتونه وضعیت رو ببینه و اگه
لازم شد دستی بازسازی کنه.

این بکاپ جدا از بکاپِ pg_dump (services/backup_sender.py) هست: اون برای بازیابیِ کاملِ دیتابیسه.

فقط وقتی فعاله که EXCEL_BACKUP_CHAT_ID تو .env تنظیم شده باشه. فاصله‌ی ارسال با
EXCEL_BACKUP_INTERVAL_HOURS (پیش‌فرض ۳ ساعت) تنظیم میشه. زمانِ آخرین ارسال تو دیتابیس
(AppSetting) نگه داشته میشه، پس ری‌استارت/آپدیتِ ربات باعثِ ارسالِ پشت‌سرهم نمیشه.

تعریفِ «بدهی» دقیقاً همونیه که ربات (دکمه‌ی «💰 بدهکاران» و «💰 بدهی من») استفاده می‌کنه:
سفارشِ فعالی که فاکتورش صادر شده و رسیدش «تایید» نشده (منتظر رسید / رسید ارسال‌شده و تاییدنشده / رد شده).

⚠️ این فایل شماره‌کارت‌ها، آدرس و تلفنِ مشتری‌ها رو داره؛ کانال باید «خصوصی» باشه.
"""

import asyncio
import logging
import re
from datetime import datetime, timezone
from io import BytesIO
from zoneinfo import ZoneInfo

from aiogram.types import BufferedInputFile
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from sqlalchemy import select

from config import EXCEL_BACKUP_CHAT_ID, EXCEL_BACKUP_EXTRA_SHEETS, EXCEL_BACKUP_INTERVAL_HOURS
from db import async_session
from models.app_setting import AppSetting
from models.exchange_rate import ExchangeRate
from models.order import Order
from models.payment_card import PaymentCard
from models.product import Product
from models.shipping_cost import ShippingCost
from models.user import BotUser
from utils import force_text_cells

logger = logging.getLogger(__name__)

IRAN_TZ = ZoneInfo("Asia/Tehran")
RETRY_SECONDS = 300
MAX_FILE_BYTES = 49 * 1024 * 1024  # سقفِ ارسال فایل توسط ربات‌ها ۵۰ مگابایته
LAST_SENT_KEY = "excel_backup_last_sent"

STAGE_LABELS = {
    1: "ثبت‌شده توسط کاربر",
    2: "تایید‌شده توسط ادمین",
    3: "فاکتور ارسال‌شده",
    4: "رسید ارسال‌شده",
    5: "باربری: رسید دریافت شد",
    6: "باربری: پرداخت شد",
    7: "بسته ارسال شد",
}

KIND_GOODS = "کالا"
KIND_FREIGHT = "باربری"  # شاملِ فاکتورهای باربری و هزینه‌ی ارسال (محصولاتِ is_freight)

# وضعیتِ فاکتورِ هر «سفارش» (شیتِ ۱)
INV_NOT_ISSUED = "⏳ فاکتور صادر نشده"
INV_ISSUED = "📄 صادر شده"
INV_PAID = "✅ پرداخت شده"

# وضعیتِ پرداختِ هر «فاکتور» (شیت‌های ۲ و فاکتورها)
PAY_PAID = "✅ پرداخت‌شده"
PAY_REJECTED = "❌ رسید رد شده"
PAY_WAITING_VERIFY = "🕵️ رسید ارسال‌شده، در انتظار تایید"
PAY_WAITING_RECEIPT = "⏳ منتظر ارسال رسید"
PAY_CANCELLED = "🚫 لغو شده"

_FILLS = {
    PAY_PAID: "C6EFCE",
    PAY_REJECTED: "FFC7CE",
    PAY_WAITING_VERIFY: "FFEB9C",
    PAY_WAITING_RECEIPT: "FFEB9C",
    PAY_CANCELLED: "D9D9D9",
    INV_PAID: "C6EFCE",
    INV_ISSUED: "FFEB9C",
    INV_NOT_ISSUED: "D9D9D9",
}

FONT = "Arial"


# ==================== توابعِ کمکی ====================


def _fmt_dt(dt: datetime | None) -> str:
    """زمان رو به وقتِ تهران تبدیل و فرمت می‌کنه (بدونِ tzinfo یعنی UTC)."""
    if dt is None:
        return ""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IRAN_TZ).strftime("%Y-%m-%d %H:%M")


def _fmt_local(dt: datetime | None) -> str:
    """برای فیلدهایی که از قبل به وقتِ محلیِ تهران و بدونِ tzinfo ذخیره شدن (زمان‌بندی/مهلت محصول)."""
    return dt.strftime("%Y-%m-%d %H:%M") if dt else ""


def _who(username, full_name, user_id) -> str:
    if username:
        return f"@{username}"
    return full_name or str(user_id)


def _receipt_label(order) -> str:
    if order.payment_mark == "verified":
        return "✅ تایید شده"
    if order.payment_mark == "rejected":
        return "❌ رد شده"
    if order.stage >= 4:
        return "🕵️ در انتظار تایید"
    return "رسید ارسال نشده"


def _item_title(title: str, order) -> str:
    variant = " / ".join(x for x in [order.color, order.size] if x)
    return f"{title} ({variant})" if variant else title


def _payment_status(orders: list) -> str:
    active = [o for o in orders if o.status == "active"]
    if not active:
        return PAY_CANCELLED
    if all(o.payment_mark == "verified" for o in active):
        return PAY_PAID
    if any(o.payment_mark == "rejected" for o in active):
        return PAY_REJECTED
    if all(o.stage >= 4 for o in active):
        return PAY_WAITING_VERIFY
    return PAY_WAITING_RECEIPT


SHIPPING_REQUEST_RE = re.compile(r"^📦 هزینه ارسال \((.+)\)")


def shipping_method_of(title: str, is_freight: bool) -> str | None:
    """اگه این سفارش «درخواست ارسال» مشتری باشه (پست/ماهکس) نوعش رو برمی‌گردونه، وگرنه None."""
    if not is_freight:
        return None
    m = SHIPPING_REQUEST_RE.match(title or "")
    return m.group(1) if m else None


def order_invoice_status(order) -> tuple[str, str]:
    """
    وضعیتِ فاکتورِ «یک سفارش» برای شیتِ سفارش‌های جاری: (وضعیت، جزئیات).
      - فاکتور صادر نشده : هنوز ادمین تایید/فاکتورش نکرده
      - صادر شده         : فاکتور برای مشتری ارسال شده و رسیدش هنوز «تایید» نشده
                           (جزئیات: منتظر رسید / رسید ارسال‌شده و در انتظار تایید / رسید رد شده)
      - پرداخت شده       : رسید تایید (✅) شده
    """
    if order.invoiced_amount is None:
        return INV_NOT_ISSUED, ""
    if order.payment_mark == "verified":
        return INV_PAID, "رسید تایید شده"
    if order.payment_mark == "rejected":
        return INV_ISSUED, "❌ رسید رد شده"
    if order.stage >= 4:
        return INV_ISSUED, "🕵️ رسید ارسال شده، در انتظار تایید"
    return INV_ISSUED, "⏳ منتظر ارسال رسید"


def username_sort_key(username, name, user_id) -> tuple:
    """مرتب‌سازی بر اساس یوزرنیم (الفبایی، بدون توجه به بزرگ/کوچکی)؛ کسانی که یوزرنیم ندارن آخرِ لیست."""
    if username:
        return (0, username.lower(), user_id or 0)
    return (1, (name or "").lower(), user_id or 0)


def build_invoice_rows(orders_with_titles: list[tuple], card_titles: dict[int, str]) -> list[dict]:
    """
    سفارش‌های فاکتورشده رو به «فاکتور» تبدیل می‌کنه: همه‌ی سفارش‌های یک پیامِ فاکتور = یک فاکتور.
    شناسه‌ی فاکتور = کوچک‌ترین آیدیِ سفارش‌های همون فاکتور (همونی که تو لیستِ بدهکارها هم دیده میشه).
    ورودی: لیستِ (سفارش، عنوان محصول، is_freight).

    فیلد «due» (مانده‌ی بدهی) = مجموعِ مبلغِ سفارش‌های فعالِ این فاکتور که رسیدشون تایید نشده؛ دقیقاً
    همون تعریفی که ربات برای «بدهی» داره.
    """
    groups: dict[tuple, list[tuple]] = {}
    for order, title, is_freight in orders_with_titles:
        if order.invoiced_amount is None:
            continue
        key = (order.user_id, order.invoice_message_id) if order.invoice_message_id else (order.user_id, None, order.id)
        groups.setdefault(key, []).append((order, title, is_freight))

    rows = []
    for group in groups.values():
        orders = [g[0] for g in group]
        status = _payment_status(orders)
        # فاکتورِ لغوشده رو با همه‌ی سفارش‌هاش نشون میدیم؛ فاکتورِ عادی فقط با سفارش‌های فعال
        counted = group if status == PAY_CANCELLED else [g for g in group if g[0].status == "active"]
        # باربری فقط وقتی که همه‌ی آیتم‌های فاکتور باربری/هزینه‌ی ارسال باشن (در عمل هر فاکتور فقط یک نوع داره)
        kind = KIND_FREIGHT if all(g[2] for g in group) else KIND_GOODS

        goods = sum(g[0].invoiced_amount or 0 for g in counted)
        penalty = sum(g[0].penalty_amount or 0 for g in counted)
        due = sum(
            (o.invoiced_amount or 0) + (o.penalty_amount or 0)
            for o in orders
            if o.status == "active" and o.payment_mark != "verified"
        )
        items = [_item_title(g[1], g[0]) for g in counted]
        if penalty:
            items.append("جریمه")

        first = group[0][0]
        created = min((o.created_at for o in orders if o.created_at), default=None)
        rows.append(
            {
                "id": min(o.id for o in orders),
                "user_id": first.user_id,
                "created": created,
                "username": first.username,
                "who": _who(first.username, first.full_name, first.user_id),
                "name": first.full_name or "",
                "kind": kind,
                "items": "، ".join(items),
                "goods": goods,
                "penalty": penalty,
                "total": goods + penalty,
                "due": due,
                "status": status,
                "card": card_titles.get(first.card_id, ""),
            }
        )
    rows.sort(key=lambda r: r["id"])
    return rows


def is_unpaid(invoice_row: dict) -> bool:
    """فاکتورِ پرداخت‌نشده = نه پرداخت‌شده و نه لغو (همون تعریفِ «بدهی»)."""
    return invoice_row["status"] not in (PAY_PAID, PAY_CANCELLED)


def build_debtor_rows(invoice_rows: list[dict], users: dict | None = None) -> list[dict]:
    """
    بدهکاران: برای هر کاربر، مجموعِ مانده‌ی بدهیِ فاکتورهای پرداخت‌نشده‌اش (کالا و باربری جدا + جمع کل).
    مرتب‌سازی: بیشترین بدهی اول (اگه مساوی بود، بر اساس یوزرنیم).
    """
    users = users or {}
    per_user: dict[int, dict] = {}
    for r in invoice_rows:
        if not is_unpaid(r):
            continue
        d = per_user.setdefault(
            r["user_id"],
            {
                "user_id": r["user_id"],
                "username": r["username"],
                "who": r["who"],
                "name": r["name"],
                "count": 0,
                "goods": 0.0,
                "freight": 0.0,
            },
        )
        d["count"] += 1
        if r["kind"] == KIND_FREIGHT:
            d["freight"] += r["due"]
        else:
            d["goods"] += r["due"]

    out = []
    for d in per_user.values():
        u = users.get(d["user_id"])
        d["phone"] = (u.phone if u and u.phone else "")
        if u and u.real_name:
            d["name"] = u.real_name
        d["total"] = d["goods"] + d["freight"]
        out.append(d)
    out.sort(key=lambda d: (-d["total"], username_sort_key(d["username"], d["name"], d["user_id"])))
    return out


# ==================== ساختِ فایل ====================


def _write_sheet(wb: Workbook, title: str, headers: list[str], rows: list[list], widths: list[int],
                 *, money_cols: tuple[int, ...] = (), status_col: int | None = None, total_cols: tuple[int, ...] = (),
                 total_label: str | None = None):
    ws = wb.create_sheet(title)
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for cell in ws[1]:
        cell.font = Font(name=FONT, bold=True, size=10)
        cell.fill = PatternFill("solid", fgColor="D9E1F2")
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    for row in rows:
        ws.append(row)
        r = ws.max_row
        for c in range(1, len(headers) + 1):
            cell = ws.cell(row=r, column=c)
            cell.font = Font(name=FONT, size=10)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            if c in money_cols:
                cell.number_format = "#,##0"
        if status_col:
            fill = _FILLS.get(str(row[status_col - 1]))
            if fill:
                ws.cell(row=r, column=status_col).fill = PatternFill("solid", fgColor=fill)

    if total_cols and rows:
        # فاکتورهای لغوشده تو جمع حساب نمیشن
        counted = [row for row in rows if not status_col or row[status_col - 1] != PAY_CANCELLED]
        label = total_label or ("جمع کل (بدون لغوشده‌ها)" if status_col else "جمع کل")
        ws.append([label] + [""] * (len(headers) - 1))
        r = ws.max_row
        for c in total_cols:
            # مقدار ثابت (نه فرمول): تا تو پیش‌نمایشِ موبایل/تلگرام هم جمع دیده بشه
            total = sum(row[c - 1] for row in counted if isinstance(row[c - 1], (int, float)))
            ws.cell(row=r, column=c, value=total).number_format = "#,##0"
        for c in range(1, len(headers) + 1):
            ws.cell(row=r, column=c).font = Font(name=FONT, size=10, bold=True)

    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{len(rows) + 1}"
    return ws


def build_backup_workbook(data: dict, generated_at: datetime, include_extra: bool = True) -> tuple[BytesIO, dict]:
    """
    data: {orders: [(Order, product_title, is_freight)], products, users, cards, rates, shipping, settings}
    include_extra: اگه False باشه فقط ۳ شیتِ اصلی ساخته میشه.
    خروجی: (فایل، آمارِ خلاصه برای کپشن)
    """
    card_titles = {c.id: c.title for c in data["cards"]}
    users = {u.user_id: u for u in data["users"]}
    invoices = build_invoice_rows(data["orders"], card_titles)
    unpaid = sorted(
        (r for r in invoices if is_unpaid(r)),
        key=lambda r: (username_sort_key(r["username"], r["name"], r["user_id"]), r["id"]),
    )
    debtors = build_debtor_rows(invoices, users)

    # شناسه‌ی فاکتورِ هر سفارش (برای ستونِ «شناسه فاکتور»)
    order_key: dict[int, tuple] = {}
    by_key: dict[tuple, int] = {}
    for order, _, _ in data["orders"]:
        if order.invoiced_amount is None:
            continue
        key = (order.user_id, order.invoice_message_id) if order.invoice_message_id else (order.user_id, None, order.id)
        by_key[key] = min(by_key.get(key, order.id), order.id)
        order_key[order.id] = key
    order_invoice_id = {oid: by_key[k] for oid, k in order_key.items()}

    wb = Workbook()
    wb.remove(wb.active)

    # --- ۱) سفارش‌های جاری: همه‌ی سفارش‌های فعال + وضعیتِ فاکتور ---
    rows = []
    for o, title, is_freight in data["orders"]:
        if o.status != "active" or shipping_method_of(title, is_freight):
            continue  # درخواست‌های ارسال تو شیتِ جداگانه‌ی خودشون هستن
        inv_status, detail = order_invoice_status(o)
        rows.append(
            [
                o.id, _fmt_dt(o.created_at), _who(o.username, o.full_name, o.user_id), o.full_name or "",
                title, o.color or "", o.size or "",
                inv_status, detail,
                o.invoiced_amount if o.invoiced_amount is not None else "",
                o.penalty_amount or 0,
                order_invoice_id.get(o.id, ""), card_titles.get(o.card_id, ""),
            ]
        )
    _write_sheet(
        wb, "سفارش‌های جاری",
        ["شناسه سفارش", "تاریخ ثبت", "یوزرنیم", "نام", "محصول", "رنگ", "سایز", "وضعیت فاکتور", "جزئیات پرداخت",
         "مبلغ فاکتور (تومان)", "جریمه (تومان)", "شناسه فاکتور", "کارت"],
        rows, [10, 17, 22, 20, 30, 12, 10, 18, 32, 18, 14, 12, 22],
        money_cols=(10, 11), status_col=8, total_cols=(10, 11), total_label="جمع کل",
    )

    # --- ۲) فاکتورهای پرداخت‌نشده (مرتب‌شده بر اساس یوزرنیم) ---
    rows = []
    for r in unpaid:
        u = users.get(r["user_id"])
        rows.append(
            [
                r["who"], (u.real_name if u and u.real_name else r["name"]), (u.phone if u and u.phone else ""),
                r["id"], _fmt_dt(r["created"]), r["kind"], r["items"],
                r["goods"], r["penalty"], r["total"], r["due"], r["status"], r["card"],
            ]
        )
    _write_sheet(
        wb, "فاکتورهای پرداخت‌نشده",
        ["یوزرنیم", "نام", "تلفن", "شناسه فاکتور", "تاریخ ثبت سفارش", "نوع فاکتور", "بابت", "مبلغ اقلام (تومان)",
         "جریمه (تومان)", "مبلغ کل فاکتور (تومان)", "مانده بدهی (تومان)", "وضعیت پرداخت", "کارت"],
        rows, [24, 20, 16, 12, 17, 12, 45, 18, 14, 20, 18, 30, 22],
        money_cols=(8, 9, 10, 11), status_col=12, total_cols=(10, 11), total_label="جمع کل",
    )

    # --- ۳) بدهکاران + جمع کلِ بدهی ---
    rows = [
        [d["who"], d["name"], d["phone"], d["count"], d["goods"], d["freight"], d["total"]]
        for d in debtors
    ]
    _write_sheet(
        wb, "بدهکاران",
        ["یوزرنیم", "نام", "تلفن", "تعداد فاکتور باز", "بدهی فاکتور کالا (تومان)", "بدهی باربری (تومان)",
         "جمع کل بدهی (تومان)"],
        rows, [24, 22, 16, 16, 22, 20, 22], money_cols=(5, 6, 7), total_cols=(4, 5, 6, 7), total_label="جمع کل همه‌ی بدهی‌ها",
    )

    # --- ۴) درخواست‌های ارسال (پست/ماهکس) - جدا از سفارش‌های کالا ---
    rows = []
    for o, title, is_freight in data["orders"]:
        method = shipping_method_of(title, is_freight)
        if o.status != "active" or not method:
            continue
        u = users.get(o.user_id)
        inv_status, detail = order_invoice_status(o)
        rows.append(
            [
                o.id, _fmt_dt(o.created_at), _who(o.username, o.full_name, o.user_id),
                (u.real_name if u and u.real_name else o.full_name or ""), (u.phone if u and u.phone else ""),
                (u.address if u and u.address else ""), method,
                o.invoiced_amount if o.invoiced_amount is not None else "",
                inv_status, detail, order_invoice_id.get(o.id, ""),
            ]
        )
    _write_sheet(
        wb, "درخواست‌های ارسال",
        ["شناسه سفارش", "تاریخ درخواست", "یوزرنیم", "نام", "تلفن", "آدرس", "نوع ارسال", "هزینه ارسال (تومان)",
         "وضعیت فاکتور", "جزئیات پرداخت", "شناسه فاکتور"],
        rows, [10, 17, 22, 20, 16, 45, 12, 18, 18, 32, 12],
        money_cols=(8,), status_col=9, total_cols=(8,), total_label="جمع کل",
    )

    if include_extra:
        # --- ۵) همه‌ی فاکتورها (با پرداخت‌شده‌ها و لغوشده‌ها) ---
        rows = [
            [r["id"], _fmt_dt(r["created"]), r["who"], r["name"], r["kind"], r["items"], r["goods"], r["penalty"],
             r["total"], r["status"], r["card"]]
            for r in invoices
        ]
        _write_sheet(
            wb, "همه فاکتورها",
            ["شناسه فاکتور", "تاریخ ثبت", "یوزرنیم", "نام", "نوع فاکتور", "بابت", "مبلغ اقلام (تومان)",
             "جریمه (تومان)", "مبلغ کل (تومان)", "وضعیت پرداخت", "کارت"],
            rows, [10, 17, 22, 20, 12, 45, 18, 14, 18, 30, 22], money_cols=(7, 8, 9), status_col=10, total_cols=(9,),
        )

        # --- ۵) همه‌ی سفارش‌ها (شاملِ لغوشده‌ها) ---
        rows = []
        for o, title, _ in data["orders"]:
            rows.append(
                [
                    o.id, _fmt_dt(o.created_at), _who(o.username, o.full_name, o.user_id), o.full_name or "",
                    title, o.color or "", o.size or "",
                    "فعال" if o.status == "active" else "🚫 لغو شده",
                    STAGE_LABELS.get(o.stage, str(o.stage)), _receipt_label(o),
                    o.invoiced_amount if o.invoiced_amount is not None else "",
                    o.penalty_amount or 0,
                    order_invoice_id.get(o.id, ""), card_titles.get(o.card_id, ""),
                ]
            )
        _write_sheet(
            wb, "همه سفارش‌ها",
            ["شناسه سفارش", "تاریخ ثبت", "یوزرنیم", "نام", "محصول", "رنگ", "سایز", "وضعیت سفارش",
             "مرحله", "وضعیت رسید", "مبلغ فاکتور (تومان)", "جریمه (تومان)", "شناسه فاکتور", "کارت"],
            rows, [10, 17, 22, 20, 30, 12, 10, 14, 22, 20, 18, 14, 12, 22], money_cols=(11, 12),
        )

        # --- ۶) کاربران ---
        rows = [
            [u.user_id, f"@{u.username}" if u.username else "", u.full_name or "", u.real_name or "",
             u.phone or "", u.address or "", "بله" if u.profile_completed else "خیر", _fmt_dt(u.created_at)]
            for u in data["users"]
        ]
        _write_sheet(
            wb, "کاربران",
            ["آیدی عددی", "یوزرنیم", "نام تلگرام", "نام واقعی", "تلفن", "آدرس", "پروفایل کامل", "تاریخ عضویت"],
            rows, [14, 22, 20, 20, 16, 45, 12, 17],
        )

        # --- ۷) محصولات ---
        def kind(p):
            return "باربری/ارسال" if p.is_freight else ("کالای متفرقه" if p.is_misc else "عادی")

        rows = [
            [p.id, p.title, p.price, p.currency, kind(p), p.max_orders if p.max_orders is not None else "",
             card_titles.get(p.card_id, ""), "بله" if p.posted else "خیر", _fmt_local(p.scheduled_at),
             _fmt_local(p.expires_at), "بله" if p.order_disabled else "خیر", _fmt_dt(p.created_at)]
            for p in data["products"]
        ]
        _write_sheet(
            wb, "محصولات",
            ["شناسه", "عنوان", "قیمت", "واحد", "نوع", "حداکثر سفارش", "کارت", "پست‌شده", "زمان‌بندی",
             "مهلت سفارش", "سفارش غیرفعال", "تاریخ ساخت"],
            rows, [8, 32, 12, 8, 14, 12, 22, 10, 17, 17, 14, 17], money_cols=(3,),
        )

        # --- ۸) تنظیمات (نرخ ارز، هزینه ارسال، کارت‌ها، تنظیمات ساده) ---
        ws = wb.create_sheet("تنظیمات")
        ws.sheet_view.rightToLeft = True

        first_block = [True]

        def block(title, headers, block_rows):
            if not first_block[0]:
                ws.append([])  # فاصله بین بلاک‌ها
            first_block[0] = False
            ws.append([title])
            ws.cell(row=ws.max_row, column=1).font = Font(name=FONT, bold=True, size=11)
            ws.append(headers)
            for cell in ws[ws.max_row]:
                if cell.value is not None:
                    cell.font = Font(name=FONT, bold=True, size=10)
                    cell.fill = PatternFill("solid", fgColor="D9E1F2")
            for r in block_rows:
                ws.append(r)
                for cell in ws[ws.max_row]:
                    cell.font = Font(name=FONT, size=10)

        block("نرخ ارز", ["ارز", "نرخ به تومان", "آخرین تغییر"],
              [[r.currency, r.rate_to_toman, _fmt_dt(r.updated_at)] for r in data["rates"]])
        block("هزینه ارسال", ["روش", "هزینه (تومان)", "آخرین تغییر"],
              [[s.method, s.price, _fmt_dt(s.updated_at)] for s in data["shipping"]])
        block("کارت‌ها", ["عنوان", "شماره کارت", "صاحب کارت", "آیدی گروه/کانال رسیدها", "فعال"],
              [[c.title, c.card_number, c.holder_name or "", c.chat_id, "بله" if c.is_active else "خیر"]
               for c in data["cards"]])
        block("تنظیمات ربات", ["کلید", "مقدار"], [[a.key, a.value or ""] for a in data["settings"]])
        for i, w in enumerate([26, 24, 22, 26, 10], start=1):
            ws.column_dimensions[get_column_letter(i)].width = w

    # نامِ تلگرام/آدرس/عنوان کالا ورودیِ کاربره؛ هیچ مقداری نباید به‌عنوان فرمولِ اکسل اجرا بشه
    force_text_cells(wb)

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)

    stats = {
        "orders": len(data["orders"]),
        "current_orders": sum(
            1 for o, t, f in data["orders"] if o.status == "active" and not shipping_method_of(t, f)
        ),
        "shipping_requests": sum(
            1 for o, t, f in data["orders"] if o.status == "active" and shipping_method_of(t, f)
        ),
        "invoices": len(invoices),
        "paid_invoices": sum(1 for r in invoices if r["status"] == PAY_PAID),
        "unpaid_invoices": len(unpaid),
        "debtors": len(debtors),
        "debt_total": sum(d["total"] for d in debtors),
        "debt_goods": sum(d["goods"] for d in debtors),
        "debt_freight": sum(d["freight"] for d in debtors),
    }
    return buf, stats


# ==================== خواندن از دیتابیس و ارسال ====================


async def _load_data() -> dict:
    async with async_session() as session:
        orders = (
            await session.execute(
                select(Order, Product.title, Product.is_freight)
                .join(Product, Order.product_id == Product.id)
                .order_by(Order.id)
            )
        ).all()
        data = {
            "orders": [(o, t, bool(f)) for o, t, f in orders],
            "products": list((await session.execute(select(Product).order_by(Product.id))).scalars().all()),
            "users": list((await session.execute(select(BotUser).order_by(BotUser.created_at))).scalars().all()),
            "cards": list((await session.execute(select(PaymentCard).order_by(PaymentCard.id))).scalars().all()),
            "rates": list((await session.execute(select(ExchangeRate).order_by(ExchangeRate.currency))).scalars().all()),
            "shipping": list((await session.execute(select(ShippingCost).order_by(ShippingCost.method))).scalars().all()),
            "settings": [
                a for a in (await session.execute(select(AppSetting).order_by(AppSetting.key))).scalars().all()
                if a.key != LAST_SENT_KEY
            ],
        }
        return data


async def _get_last_sent() -> datetime | None:
    async with async_session() as session:
        row = await session.get(AppSetting, LAST_SENT_KEY)
    if row and row.value:
        try:
            return datetime.fromisoformat(row.value)
        except ValueError:
            return None
    return None


async def _set_last_sent(when: datetime) -> None:
    async with async_session() as session:
        row = await session.get(AppSetting, LAST_SENT_KEY)
        if row:
            row.value = when.isoformat()
        else:
            session.add(AppSetting(key=LAST_SENT_KEY, value=when.isoformat()))
        await session.commit()


async def send_excel_backup(bot, chat_id: int | None = None, *, record: bool = True) -> None:
    """
    فایلِ اکسل رو می‌سازه و می‌فرسته.
    chat_id: مقصد (پیش‌فرض EXCEL_BACKUP_CHAT_ID). record=False یعنی ارسالِ دستی (مثلاً درخواستِ ادمین)
    که نباید زمانِ «آخرین ارسالِ دوره‌ای» رو جابه‌جا کنه.
    """
    chat_id = chat_id or EXCEL_BACKUP_CHAT_ID
    now = datetime.now(timezone.utc)
    data = await _load_data()
    # ساختِ فایل CPU-bound و sync هست؛ تو thread جدا اجرا میشه تا ربات هنگ نکنه
    buf, stats = await asyncio.to_thread(build_backup_workbook, data, now, EXCEL_BACKUP_EXTRA_SHEETS)
    content = buf.read()
    stamp = now.astimezone(IRAN_TZ).strftime("%Y%m%d_%H%M")

    if len(content) > MAX_FILE_BYTES:
        await bot.send_message(chat_id, f"⚠️ فایل اکسل ({len(content) / 1024 / 1024:.0f}MB) برای ارسال تو تلگرام زیادی بزرگه.")
    else:
        caption = (
            f"📊 گزارش سفارش‌ها — {now.astimezone(IRAN_TZ).strftime('%Y-%m-%d %H:%M')} (تهران)\n"
            f"سفارش‌های جاری: {stats['current_orders']} | درخواست‌های ارسال: {stats['shipping_requests']}\n"
            f"فاکتور پرداخت‌نشده: {stats['unpaid_invoices']} | پرداخت‌شده: {stats['paid_invoices']}\n"
            f"بدهکاران: {stats['debtors']} نفر | جمع کل بدهی: {stats['debt_total']:,.0f} تومان\n"
            f"(کالا: {stats['debt_goods']:,.0f} | باربری: {stats['debt_freight']:,.0f})"
        )
        await bot.send_document(chat_id, BufferedInputFile(content, filename=f"orders_{stamp}.xlsx"), caption=caption)
    if record:
        await _set_last_sent(now)


async def run_excel_backup_sender(bot) -> None:
    if not EXCEL_BACKUP_CHAT_ID:
        return
    # حداقل ۱۵ دقیقه: اگه EXCEL_BACKUP_INTERVAL_HOURS اشتباهی ۰ یا منفی تنظیم بشه، ربات نباید
    # پشت‌سرهم فایل بفرسته (flood) و کانال رو خراب کنه
    interval = max(EXCEL_BACKUP_INTERVAL_HOURS, 0.25) * 3600
    delay = 0.0
    try:
        last = await _get_last_sent()
        if last:
            if last.tzinfo is None:
                last = last.replace(tzinfo=timezone.utc)
            delay = max(0.0, interval - (datetime.now(timezone.utc) - last).total_seconds())
    except Exception:
        logger.exception("خوندنِ زمانِ آخرین بکاپِ اکسل ناموفق بود؛ همین الان ارسال میشه")

    while True:
        if delay:
            await asyncio.sleep(delay)
        try:
            await send_excel_backup(bot)
            delay = interval
        except Exception:
            logger.exception("ارسال بکاپ اکسل ناموفق بود؛ %s ثانیه‌ی دیگه دوباره تلاش میشه", RETRY_SECONDS)
            delay = RETRY_SECONDS
