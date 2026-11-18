import asyncio, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["DATABASE_URL"] = "sqlite+aiosqlite:////tmp/flow.db"
os.environ["ADMIN_IDS"] = "999"
if os.path.exists("/tmp/flow.db"): os.remove("/tmp/flow.db")
from sqlalchemy import select
from db import init_db, async_session
from models.order import Order
from models.product import Product
from models.payment_card import PaymentCard
from models.user import BotUser
from services import order_service as S, user_service as U
from keyboards.cards import receipt_verify_keyboard
from utils import parse_amount

class Sent: 
    def __init__(s, i): s.message_id = i
class Bot:
    def __init__(s): s.n = 100; s.sent = []; s.deleted = []; s.fail = False
    async def send_message(s, chat, text, **k):
        if s.fail: raise RuntimeError("blocked")
        await asyncio.sleep(0.01); s.n += 1; s.sent.append((chat, text)); return Sent(s.n)
    send_photo = send_message
    async def delete_message(s, chat, mid): s.deleted.append(mid)

async def main():
    await init_db()
    async with async_session() as s:
        card = PaymentCard(title="c", card_number="6037", chat_id=-1); s.add(card); await s.commit()
        p = Product(title="کیف", price=100, currency="تومان", card_id=card.id, max_orders=2); s.add(p); await s.commit()
        pid = p.id
    # --- ظرفیت: ۵ کلیکِ هم‌زمان با max_orders=2 ---
    res = await asyncio.gather(*[S.create_order(pid, 1000 + i, f"u{i}", "n") for i in range(5)])
    assert sum(1 for o, st in res if st == "created") == 2, [st for _, st in res]

    # --- دوبار تایید هم‌زمان => یک فاکتور ---
    ids = [o.id for o, st in res if st == "created"]
    bot = Bot()
    r1, r2 = await asyncio.gather(S.confirm_orders_and_invoice(ids, bot), S.confirm_orders_and_invoice(ids, bot))
    assert len(bot.sent) == 2 and len(r1["invoiced"]) + len(r2["invoiced"]) == 2, bot.sent

    # --- حذف سفارشِ فاکتورشده ممنوع ---
    assert await S.delete_orders(ids) == 0

    # --- رسید: دو عکس هم‌زمان => فقط یکی claim ---
    async with async_session() as s:
        o = (await s.execute(select(Order).where(Order.id == ids[0]))).scalar_one()
        uid, mid = o.user_id, o.invoice_message_id
    c = await asyncio.gather(S.claim_invoice_for_receipt(uid, mid), S.claim_invoice_for_receipt(uid, mid))
    assert sorted(len(x) for x in c) == [0, 1]
    # callback کوتاه‌تر از ۶۴ بایت حتی برای آیدی‌های بزرگ
    kb = receipt_verify_keyboard(7_000_000_000, 123456)
    assert all(len(b.callback_data.encode()) <= 64 for b in kb.inline_keyboard[0])

    # --- تایید: فقط stage 4 ---
    upd = await S.set_payment_mark([ids[0], ids[1]], "verified")
    assert [x.id for x in upd] == [ids[0]]          # ids[1] هنوز stage 3 => علامت نمی‌خوره
    assert (await S.get_user_debt(uid))["total"] == 0

    # --- جریمه: شکست ارسال => هیچ تغییری ---
    async with async_session() as s:
        o2 = await s.get(Order, ids[1]); uid2, mid2 = o2.user_id, o2.invoice_message_id
    bot.fail = True
    r = await S.apply_penalty_and_resend_invoice(uid2, mid2, 500, bot)
    assert r == {"ok": False, "reason": "send_failed"}
    assert (await S.get_order(ids[1])).penalty_amount == 0 and bot.deleted == []
    bot.fail = False
    r = await S.apply_penalty_and_resend_invoice(uid2, mid2, 500, bot)
    assert r["ok"] and r["total"] == 600 and mid2 in bot.deleted
    assert (await S.get_order(ids[1])).penalty_amount == 500

    # --- یوزرنیم با underscore ---
    await U.ensure_user(1, "ali_reza", "A"); await U.ensure_user(2, "aliXreza", "B")
    assert (await U.find_by_username("@Ali_Reza")).user_id == 1
    await U.ensure_user(3, "ali_reza", "C")             # یوزرنیم دست‌به‌دست شد
    assert (await U.find_by_username("ali_reza")).user_id == 3
    assert (await U.get_user(1)).username is None

    # --- parse_amount ---
    assert parse_amount("۵۰,۰۰۰") == 50000 and parse_amount("nan") is None and parse_amount("-5") is None
    assert parse_amount("inf") is None and parse_amount("0") is None and parse_amount(None) is None
    print("FLOW OK")
asyncio.run(main())
