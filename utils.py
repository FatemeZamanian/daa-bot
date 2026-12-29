"""ابزارهای کوچکِ مشترک بین هندلرها و سرویس‌ها."""

import math
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

IRAN_TZ = ZoneInfo("Asia/Tehran")

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def parse_amount(text: str | None, *, allow_zero: bool = False) -> float | None:
    """
    مبلغ/قیمت/نرخ رو از متنِ کاربر می‌خونه (اعداد فارسی و جداکننده‌ی هزارگان هم قبوله).
    اگه متن خالی، غیرعددی، منفی، صفر (مگه allow_zero) یا nan/inf باشه None برمی‌گردونه.
    قبلاً float() خام استفاده می‌شد و «nan»، «inf» یا عدد منفی هم قبول می‌شد.
    """
    if not text:
        return None
    cleaned = text.strip().translate(_DIGITS)
    for ch in (",", "٬", "،", " "):
        cleaned = cleaned.replace(ch, "")
    try:
        value = float(cleaned)
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0 or (value == 0 and not allow_zero):
        return None
    return value


def force_text_cells(wb) -> None:
    """
    جلوگیری از «Formula Injection» در فایل‌های اکسل: openpyxl هر رشته‌ای که با «=» شروع بشه رو
    فرمول ذخیره می‌کنه. اسمِ تلگرام/آدرس/عنوانِ کالا ورودیِ کاربره (مثلاً اسمی مثل
    =HYPERLINK(...))، پس هر سلولِ فرمولی رو به متنِ ساده تبدیل می‌کنیم.
    ما هیچ‌جا عمداً فرمول نمی‌نویسیم، پس این کار چیزی رو خراب نمی‌کنه.
    """
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            for cell in row:
                if cell.data_type == "f":
                    cell.data_type = "s"


def to_tehran(dt: datetime) -> datetime:
    """زمانِ دیتابیس (UTC) رو به وقتِ تهران می‌بره؛ بدونِ tzinfo یعنی UTC."""
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(IRAN_TZ)


def fmt_tehran(dt: datetime | None) -> str:
    return to_tehran(dt).strftime("%Y-%m-%d %H:%M") if dt else "-"
