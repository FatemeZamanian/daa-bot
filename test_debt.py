import asyncio, os, sys
sys.path.insert(0, "/home/claude/daa-bot-main")
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:////tmp/t.db"
if os.path.exists("/tmp/t.db"): os.remove("/tmp/t.db")
from db import init_db, async_session
from models.order import Order
from models.product import Product
from services import order_service as S

async def main():
    await init_db()
    async with async_session() as s:
        p = Product(title="کیف", price=100, currency="تومان"); s.add(p); await s.commit()
        def o(user, stage, mark, amt, pen=0, status="active", msg=1):
            return Order(product_id=p.id, user_id=user, username=f"u{user}", status=status,
                         stage=stage, payment_mark=mark, invoiced_amount=amt, penalty_amount=pen, invoice_message_id=msg)
        s.add_all([
            o(1, 1, None, None),            # هنوز فاکتور نشده -> بدهی نیست
            o(1, 3, None, 1000, msg=10),    # فاکتور صادر شده -> بدهی
            o(1, 4, None, 2000, msg=11),    # رسید فرستاده، تایید نشده -> بدهی
            o(1, 4, "rejected", 3000, 500, msg=12),  # رد شده + جریمه -> بدهی 3500
            o(1, 4, "verified", 9999, msg=13),       # تایید شده -> بدهی نیست
            o(1, 3, None, 7777, status="cancelled", msg=14),  # لغو -> بدهی نیست
            o(2, 4, "verified", 500, msg=20),        # کاملاً تسویه
            o(3, 3, None, 4000, msg=30),
        ])
        await s.commit()
    d = await S.get_user_debt(1)
    print("user1 total", d["total"], [(g["total"], g["status"]) for g in d["invoices"]])
    assert d["total"] == 1000 + 2000 + 3500
    assert (await S.get_user_debt(2))["total"] == 0
    debtors = await S.get_all_debtors()
    print([(x["user_id"], x["total"]) for x in debtors])
    assert [x["user_id"] for x in debtors] == [1, 3]
    print("\n".join(await S.format_invoice_group_lines(d["invoices"][2])))
    # تایید رسید فاکتور 10 -> از بدهی خارج میشه
    async with async_session() as s:
        from sqlalchemy import select
        r = (await s.execute(select(Order).where(Order.invoice_message_id==10))).scalar_one()
        r.payment_mark = "verified"; await s.commit()
    assert (await S.get_user_debt(1))["total"] == 5500
    print("ALL OK")
    
asyncio.run(main())
