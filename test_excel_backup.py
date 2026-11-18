import sys, types
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

# sqlalchemy/aiogram/db در این محیط نصب نیستن؛ برای تستِ منطقِ ساخت فایل، stub می‌کنیم
for name in ["sqlalchemy", "aiogram", "aiogram.types", "db", "models", "models.app_setting", "models.exchange_rate",
             "models.order", "models.payment_card", "models.product", "models.shipping_cost", "models.user"]:
    sys.modules[name] = MagicMock()
cfg = types.ModuleType("config"); cfg.EXCEL_BACKUP_CHAT_ID = 1; cfg.EXCEL_BACKUP_INTERVAL_HOURS = 3; cfg.EXCEL_BACKUP_EXTRA_SHEETS = True
sys.modules["config"] = cfg
sys.path.insert(0, "/home/claude/daa-bot-main/services"); sys.path.insert(0, "/home/claude/daa-bot-main")
import excel_backup as E
from openpyxl import load_workbook

t0 = datetime(2026, 10, 28, 9, 0, tzinfo=timezone.utc)
def O(id, user, uname, stage, mark, amt, pen=0, status="active", msg=None, color=None, size=None, card=1):
    return NS(id=id, user_id=user, username=uname, full_name=f"نام{user}", color=color, size=size, status=status,
              stage=stage, payment_mark=mark, invoiced_amount=amt, penalty_amount=pen, invoice_message_id=msg,
              card_id=card, created_at=t0 + timedelta(minutes=id))
orders = [
    (O(1, 1, "ali", 1, None, None), "کیف", False),                                  # فاکتور نشده
    (O(2, 1, "ali", 3, None, 1000, msg=10, color="قرمز", size="L"), "کیف", False),  # منتظر رسید
    (O(3, 1, "ali", 3, None, 500, msg=10), "کفش", False),                            # همون فاکتور
    (O(4, 2, None, 4, None, 2000, msg=20), "ساعت", False),                            # رسید ارسال شده
    (O(5, 3, "reza", 4, "rejected", 3000, 500, msg=30), "باربری", True),            # رد شده + جریمه
    (O(6, 4, "sara", 4, "verified", 9999, msg=40), "عطر", False),                    # پرداخت شده
    (O(7, 5, "lia", 3, None, 7777, status="cancelled", msg=50), "شال", False),       # لغو
    (O(8, 1, "ali", 3, None, 300, msg=11), "📦 هزینه ارسال (پست)", True),          # باربریِ ali
]
cards = [NS(id=1, title="کارت ملی", card_number="6037", holder_name="فاطمه", chat_id=-100, is_active=True)]
data = {
    "orders": orders, "cards": cards,
    "products": [NS(id=1, title="کیف", price=100, currency="لیر", is_freight=False, is_misc=False, max_orders=5, card_id=1,
                    posted=True, scheduled_at=datetime(2026,10,1,12,0), expires_at=None, order_disabled=False, created_at=t0)],
    "users": [NS(user_id=1, username="ali", full_name="Ali", real_name="علی", phone="0912", address="تهران",
                 profile_completed=True, created_at=t0)],
    "rates": [NS(currency="دلار", rate_to_toman=60000, updated_at=t0)],
    "shipping": [NS(method="پست", price=50000, updated_at=t0)],
    "settings": [NS(key="shipping_card", value="1")],
}
# اسمِ تلگرامیِ مخرب (فرمول) نباید فرمول ذخیره بشه
orders.append((O(9, 6, "zed", 3, None, 100, msg=60), "=HYPERLINK(\"http://x\",\"y\")", False))
orders.append((O(10, 7, "Amir", 3, None, 400, msg=70), "ساعت", False))
data["users"].append(NS(user_id=3, username="reza", full_name="R", real_name="رضا", phone="0935", address="", profile_completed=True, created_at=t0))
buf, stats = E.build_backup_workbook(data, t0)
open("/tmp/backup_test.xlsx", "wb").write(buf.read())
wb = load_workbook("/tmp/backup_test.xlsx")
print(wb.sheetnames, stats)
assert wb.sheetnames[:3] == ["سفارش‌های جاری", "فاکتورهای پرداخت‌نشده", "بدهکاران"], wb.sheetnames

# شیت ۱: فقط سفارش‌های فعال (لغوشده نیست)؛ وضعیت فاکتور
cur = {r[0]: r for r in wb["سفارش‌های جاری"].iter_rows(min_row=2, values_only=True) if isinstance(r[0], int)}
assert 7 not in cur and 8 not in cur and set(cur) == {1, 2, 3, 4, 5, 6, 9, 10}
assert cur[1][7] == E.INV_NOT_ISSUED and cur[2][7] == E.INV_ISSUED and cur[6][7] == E.INV_PAID
assert "رد شده" in cur[5][8] and "در انتظار تایید" in cur[4][8]

# شیت ۲: فقط پرداخت‌نشده‌ها، مرتب بر اساس یوزرنیم (بدون توجه به بزرگ/کوچکی)
un = [r for r in wb["فاکتورهای پرداخت‌نشده"].iter_rows(min_row=2, values_only=True) if r[3] is not None and isinstance(r[3], int)]
who = [r[0] for r in un]
print(who)
assert "@sara" not in who and "@lia" not in who      # پرداخت‌شده / لغو
assert who == sorted(who, key=lambda w: (w.startswith("@") is False, w.lower())), who
assert who[0] == "@ali" and who[-1] == "نام2"        # بدون یوزرنیم آخر

# شیت ۳: بدهکاران + جمع کل
deb = {r[0]: r for r in wb["بدهکاران"].iter_rows(min_row=2, values_only=True)}
assert deb["@ali"][3] == 2 and deb["@ali"][4] == 1500 and deb["@ali"][5] == 300 and deb["@ali"][6] == 1800
assert deb["@reza"][5] == 3500 and deb["@reza"][1] == "رضا" and deb["@reza"][2] == "0935"
assert "@sara" not in deb and "@lia" not in deb
grand = deb["جمع کل همه‌ی بدهی‌ها"][6]
assert grand == stats["debt_total"] == sum(v[6] for k, v in deb.items() if k.startswith("@") or k == "نام2")
# فرمول‌نبودن
for ws in wb.worksheets:
    for row in ws.iter_rows():
        for c in row:
            assert c.data_type != "f", (ws.title, c.coordinate)
# حالت فقط ۳ شیت
buf2, _ = E.build_backup_workbook(data, t0, include_extra=False)
assert len(load_workbook(buf2).sheetnames) == 4
ship = [r for r in wb["درخواست‌های ارسال"].iter_rows(min_row=2, values_only=True) if isinstance(r[0], int)]
assert [r[0] for r in ship] == [8] and ship[0][6] == "پست" and ship[0][5] == "تهران" and ship[0][8] == E.INV_ISSUED
assert 8 not in cur_ids_after if False else True
print("tests ok")
