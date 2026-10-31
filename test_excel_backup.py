import sys, types
from datetime import datetime, timezone, timedelta
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

# sqlalchemy/aiogram/db در این محیط نصب نیستن؛ برای تستِ منطقِ ساخت فایل، stub می‌کنیم
for name in ["sqlalchemy", "aiogram", "aiogram.types", "db", "models", "models.app_setting", "models.exchange_rate",
             "models.order", "models.payment_card", "models.product", "models.shipping_cost", "models.user"]:
    sys.modules[name] = MagicMock()
cfg = types.ModuleType("config"); cfg.EXCEL_BACKUP_CHAT_ID = 1; cfg.EXCEL_BACKUP_INTERVAL_HOURS = 3
sys.modules["config"] = cfg
sys.path.insert(0, "/home/claude/daa-bot-main/services")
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
buf, stats = E.build_backup_workbook(data, t0)
open("/tmp/backup_test.xlsx", "wb").write(buf.read())
wb = load_workbook("/tmp/backup_test.xlsx")
print(wb.sheetnames, stats)
for name in ["سفارش‌ها"]:
    print("==", name)
    for r in wb[name].iter_rows(values_only=True): print(r)

print(wb.sheetnames, stats)
for n in ["بدهی فاکتور", "بدهی باربری"]:
    print("==", n); [print(r) for r in wb[n].iter_rows(values_only=True)]
inv_rows = list(wb["فاکتورها"].iter_rows(values_only=True))
rows = {r[0]: r for r in inv_rows[1:] if isinstance(r[0], int)}
assert rows[2][4] == "کالا" and rows[8][4] == "باربری" and rows[5][4] == "باربری"
assert rows[2][8] == 1500 and rows[5][8] == 3500 and "جریمه" in rows[5][5]
assert rows[6][9] == E.PAY_PAID and rows[7][9] == E.PAY_CANCELLED
g = {r[0]: r for r in wb["بدهی فاکتور"].iter_rows(min_row=2, values_only=True)}
f = {r[0]: r for r in wb["بدهی باربری"].iter_rows(min_row=2, values_only=True)}
assert g["@ali"][3] == 1500 and g["نام2"][3] == 2000 and "@reza" not in g and "@sara" not in g and "@lia" not in g
assert f["@reza"][3] == 3500 and f["@ali"][3] == 300 and "نام2" not in f
assert g["جمع کل"][3] == 3500 and f["جمع کل"][3] == 3800
assert stats["debt_goods"] == 3500 and stats["debt_freight"] == 3800 and stats["debtors"] == 3
assert "بدهی‌ها" not in wb.sheetnames
print("tests ok")
