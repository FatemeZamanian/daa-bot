import logging

from sqlalchemy import func, select

from db import async_session
from models.order import Order
from models.product import Product
from models.payment_card import PaymentCard
from services import rate_service

logger = logging.getLogger(__name__)

# مراحل چرخه‌ی سفارش (ستون stage روی مدل Order)
STAGE_SELECTED = 1        # انتخاب توسط کاربر
STAGE_ADMIN_CONFIRMED = 2  # تایید توسط ادمین (گذرا - در همون لحظه به مرحله ۳ می‌رسه)
STAGE_INVOICE_SENT = 3    # فاکتور ارسال/دریافت شده
STAGE_RECEIPT_SENT = 4    # رسید ارسال شده
STAGE_FREIGHT_RECEIVED = 5  # باربری رسید رو دریافت کرده (بعداً پیاده‌سازی میشه)
STAGE_FREIGHT_PAID = 6      # باربری پرداخت شده (بعداً پیاده‌سازی میشه)
STAGE_SHIPPED = 7           # بسته ارسال شده (بعداً پیاده‌سازی میشه)

STAGE_LABELS = {
    STAGE_SELECTED: "1️⃣ انتخاب توسط کاربر",
    STAGE_ADMIN_CONFIRMED: "2️⃣ تایید توسط ادمین",
    STAGE_INVOICE_SENT: "3️⃣ فاکتور ارسال شده - منتظر رسید",
    STAGE_RECEIPT_SENT: "4️⃣ رسید ارسال شده",
    STAGE_FREIGHT_RECEIVED: "5️⃣ باربری رسید رو دریافت کرده",
    STAGE_FREIGHT_PAID: "6️⃣ باربری پرداخت شده",
    STAGE_SHIPPED: "7️⃣ بسته ارسال شده",
}


async def is_sold_out(product_id: int) -> bool:
    """آیا ظرفیت سفارش‌های فعال محصول پر شده است؟"""
    async with async_session() as session:
        product = await session.get(Product, product_id)
        if product is None:
            return True
        if product.max_orders is None:
            return False

        active_orders_count = await session.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.product_id == product_id, Order.status == "active")
        )
        return active_orders_count >= product.max_orders


async def is_expired(product_id: int) -> bool:
    """آیا مهلت ثبت سفارش محصول تمام شده است؟"""
    from services import product_service

    product = await product_service.get_product(product_id)
    if product is None:
        return True
    return product_service.is_expired(product)


async def create_order(
    product_id: int,
    user_id: int,
    username: str | None,
    full_name: str | None,
    color: str | None = None,
    size: str | None = None,
) -> tuple[Order | None, str]:
    """
    یک سفارش جدید ثبت می‌کند.
    وضعیت خروجی یکی از created، sold_out، expired، disabled یا admin است.
    کاربر می‌تونه از هر محصولی (حتی با رنگ/سایز یکسان) چندین بار سفارش ثبت کنه؛
    محدودیتی جز ظرفیت کلی محصول (max_orders) وجود نداره.
    """
    from config import ADMIN_IDS

    if user_id in ADMIN_IDS:
        return None, "admin"

    async with async_session() as session:
        product = await session.get(Product, product_id)
        if product is None:
            return None, "sold_out"

        from services.product_service import is_expired as product_is_expired

        if product_is_expired(product):
            return None, "expired"

        if product.order_disabled:
            return None, "disabled"

        active_orders_count = await session.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.product_id == product_id, Order.status == "active")
        )
        if product.max_orders is not None and active_orders_count >= product.max_orders:
            return None, "sold_out"

        order = Order(
            product_id=product_id,
            user_id=user_id,
            username=username,
            full_name=full_name,
            color=color,
            size=size,
        )
        session.add(order)
        await session.commit()
        await session.refresh(order)
        return order, "created"


async def get_active_orders_for_product(product_id: int) -> list[Order]:
    async with async_session() as session:
        result = await session.execute(
            select(Order)
            .where(Order.product_id == product_id, Order.status == "active")
            .order_by(Order.id)
        )
        return list(result.scalars().all())


async def get_orders_for_user(user_id: int) -> list[Order]:
    """برای نمایش «سفارش‌های من» به مشتری - شامل سفارش‌های لغوشده هم میشه."""
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(Order.user_id == user_id).order_by(Order.id.desc())
        )
        return list(result.scalars().all())


async def get_recent_active_orders(limit: int = 20) -> list[Order]:
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(Order.status == "active").order_by(Order.id.desc()).limit(limit)
        )
        return list(result.scalars().all())


async def get_order(order_id: int) -> Order | None:
    async with async_session() as session:
        return await session.get(Order, order_id)


async def cancel_order(order_id: int) -> Order | None:
    """فقط ادمین‌ها این تابع رو صدا می‌زنن. اگه سفارش پیدا نشه یا قبلا لغو شده باشه None برمی‌گردونه."""
    async with async_session() as session:
        order = await session.get(Order, order_id)
        if order is None or order.status == "cancelled":
            return None
        order.status = "cancelled"
        await session.commit()
        await session.refresh(order)
        return order


async def update_order(
    order_id: int,
    color: str | None = None,
    size: str | None = None,
) -> tuple[Order | None, str]:
    """
    رنگ/سایز سفارش فعال رو عوض می‌کند (فقط ادمین).
    وضعیت خروجی: updated، not_found، duplicate یا unchanged.
    """
    async with async_session() as session:
        order = await session.get(Order, order_id)
        if order is None or order.status == "cancelled":
            return None, "not_found"

        if order.color == color and order.size == size:
            return order, "unchanged"

        existing = await session.execute(
            select(Order).where(
                Order.product_id == order.product_id,
                Order.user_id == order.user_id,
                Order.color == color,
                Order.size == size,
                Order.status == "active",
                Order.id != order_id,
            )
        )
        if existing.scalar_one_or_none():
            return None, "duplicate"

        order.color = color
        order.size = size
        await session.commit()
        await session.refresh(order)
        return order, "updated"


# ==================== تایید سفارش و صدور فاکتور (فیچر کارت‌های واریزی) ====================

async def get_pending_orders() -> list[Order]:
    """
    سفارش‌های فعال و پرداخت‌نشده (هنوز ادمین تاییدشون نکرده) - برای صفحه‌ی
    چک‌باکسیِ تاییدِ ادمین.

    فقط سفارش‌های محصولاتی نشون داده میشه که مهلت ثبتشون تموم شده یا ظرفیتشون
    پر شده (یعنی دیگه سفارش جدیدی براشون نمیاد) - تا ادمین قبل از بسته شدنِ
    کامل سفارش‌گیری، فاکتور صادر نکنه.
    محصولات مخفیِ «کالای متفرقه» هم نشون داده نمیشن، چون خودشون در لحظه‌ی
    ساخت تایید و فاکتور میشن.
    """
    from services import product_service as _product_service

    async with async_session() as session:
        result = await session.execute(
            select(Order)
            .where(Order.status == "active", Order.stage == STAGE_SELECTED)
            .order_by(Order.product_id, Order.id)
        )
        candidates = list(result.scalars().all())

    pending: list[Order] = []
    products_cache: dict[int, Product | None] = {}
    for order in candidates:
        if order.product_id not in products_cache:
            products_cache[order.product_id] = await _product_service.get_product(order.product_id)
        product = products_cache[order.product_id]

        if product is None or product.is_misc:
            continue

        closed = _product_service.is_expired(product) or await is_sold_out(product.id)
        if not closed:
            continue

        pending.append(order)

    return pending


async def get_pending_products() -> list[tuple[Product, int]]:
    """لیست محصولاتی که سفارش در-انتظار دارن، همراه با تعداد سفارششون - برای صفحه‌ی انتخاب محصول."""
    from services import product_service as _product_service

    orders = await get_pending_orders()
    counts: dict[int, int] = {}
    for o in orders:
        counts[o.product_id] = counts.get(o.product_id, 0) + 1

    result = []
    for product_id, count in counts.items():
        product = await _product_service.get_product(product_id)
        if product is not None:
            result.append((product, count))
    return result


async def get_pending_orders_for_product(product_id: int) -> list[Order]:
    """سفارش‌های در-انتظارِ یک محصولِ خاص - برای صفحه‌ی چک‌باکسیِ یوزرنیم‌ها."""
    orders = await get_pending_orders()
    return [o for o in orders if o.product_id == product_id]


async def confirm_orders_and_invoice(order_ids: list[int], bot, rate_override: float | None = None) -> dict:
    """
    سفارش‌های انتخاب‌شده توسط ادمین رو تایید می‌کنه.

    منطق: سفارش‌ها بر اساس (کاربر، کارتِ محصول) گروه‌بندی می‌شن تا اگه یک کاربر
    چند سفارش با کارت یکسان داشته باشه، فقط یک فاکتور با مبلغ جمع‌شده براش
    ارسال بشه (به‌جای چند تراکنش جدا به یک کارت که ممکنه باعث مسدودی کارت بشه).

    rate_override: اگه داده بشه، به‌جای نرخِ ذخیره‌شده تو جدول نرخ ارز، همین مقدار
    برای تبدیل قیمتِ محصولاتِ ارزی استفاده می‌شه (چون نرخ ارز نوسان داره و ادمین
    موقع تایید هر بار می‌تونه نرخ روزِ دقیق‌تری بده). این مقدار همچنین برای
    استفاده‌های بعدی (مثل نمایش قیمت تو پست گروه) ذخیره می‌شه.

    خروجی یک dict با کلیدهای:
      - invoiced: لیست سفارش‌هایی که فاکتورشون با موفقیت ارسال شد
      - skipped_no_card: سفارش‌هایی که محصولشون هنوز کارتی انتخاب نشده (باید از
        «ویرایش محصول» یک کارت براشون تنظیم بشه)
      - failed_dm: لیست (user_id, orders) که ارسال پیوی باهاشون شکست خورده
        (معمولاً چون کاربر هنوز /start نزده)
    """
    async with async_session() as session:
        orders: list[Order] = []
        for order_id in order_ids:
            order = await session.get(Order, order_id)
            if order is None or order.status != "active" or order.stage != STAGE_SELECTED:
                continue
            orders.append(order)

        groups: dict[tuple[int, int], list[dict]] = {}
        skipped_no_card: list[Order] = []
        skipped_no_rate: list[Order] = []
        skipped_no_profile: list[Order] = []

        from services import user_service

        rate_cache: dict[str, float | None] = {}

        for order in orders:
            if not await user_service.is_profile_completed(order.user_id):
                skipped_no_profile.append(order)
                continue

            product = await session.get(Product, order.product_id)
            if product is None or not product.card_id:
                skipped_no_card.append(order)
                continue

            rate_used = None
            if product.currency == "تومان":
                toman_price = product.price
            else:
                if rate_override is not None:
                    rate_used = rate_override
                    if product.currency not in rate_cache:
                        await rate_service.upsert_rate(product.currency, rate_override)
                        rate_cache[product.currency] = rate_override
                else:
                    if product.currency not in rate_cache:
                        rate_cache[product.currency] = await rate_service.get_rate(product.currency)
                    rate_used = rate_cache[product.currency]
                if rate_used is None:
                    skipped_no_rate.append(order)
                    continue
                toman_price = product.price * rate_used

            key = (order.user_id, product.card_id)
            groups.setdefault(key, []).append(
                {"order": order, "product": product, "toman_price": toman_price, "rate_used": rate_used}
            )

        invoiced: list[Order] = []
        failed_dm: list[tuple[int, list]] = []

        for (user_id, card_id), items in groups.items():
            card = await session.get(PaymentCard, card_id)
            if card is None:
                skipped_no_card.extend(i["order"] for i in items)
                continue

            total = sum(i["toman_price"] for i in items)

            lines = ["🧾 <b>فاکتور خرید</b>", ""]
            for i in items:
                product = i["product"]
                if i["rate_used"] is not None:
                    lines.append(
                        f"• {product.title}\n"
                        f"   قیمت: {product.price:,.0f} {product.currency} × نرخ {i['rate_used']:,.0f} "
                        f"= {i['toman_price']:,.0f} تومان"
                    )
                else:
                    lines.append(f"• {product.title} — {i['toman_price']:,.0f} تومان")
            lines += [
                "",
                f"💰 مبلغ قابل پرداخت: {total:,.0f} تومان",
                "",
                f"💳 شماره کارت: <code>{card.card_number}</code>",
            ]
            if card.holder_name:
                lines.append(f"👤 به نام: {card.holder_name}")
            lines += [
                "",
                "✅ بعد از واریز، لطفاً عکسِ رسید رو دقیقاً روی همین پیام Reply کنید و بفرستید.",
            ]
            text = "\n".join(lines)

            photo_id = None
            import json as _json

            for i in items:
                try:
                    images = _json.loads(i["product"].images) if i["product"].images else []
                except Exception:
                    images = []
                if images:
                    photo_id = images[0]
                    break

            try:
                if photo_id:
                    sent = await bot.send_photo(user_id, photo_id, caption=text, parse_mode="HTML")
                else:
                    sent = await bot.send_message(user_id, text, parse_mode="HTML")
            except Exception:
                failed_dm.append((user_id, [i["order"] for i in items]))
                continue

            for i in items:
                o = i["order"]
                o.payment_status = "invoiced"  # نگه‌داشته‌شده برای سازگاری قدیمی، دیگه فعالانه چک نمیشه
                o.stage = STAGE_INVOICE_SENT
                o.card_id = card_id
                o.invoice_message_id = sent.message_id
                o.invoiced_amount = i["toman_price"]
                invoiced.append(o)

        await session.commit()

    if invoiced:
        await _post_confirmations_by_product(invoiced, bot)

    if skipped_no_profile:
        # برای هر کاربرِ ناشناخته، گرفتنِ اطلاعاتش رو شروع می‌کنیم و شناسه‌ی سفارش‌هاش
        # (و نرخ ارزِ همین لحظه، اگه بوده) رو نگه می‌داریم تا همین که اطلاعاتش کامل
        # شد، بدون نیاز به تکرار کار توسط ادمین، فاکتورش بلافاصله ارسال بشه
        from handlers.customer import start_profile_collection

        by_user: dict[int, list[int]] = {}
        for order in skipped_no_profile:
            by_user.setdefault(order.user_id, []).append(order.id)

        for user_id, pending_order_ids in by_user.items():
            await start_profile_collection(
                bot, user_id, pending_order_ids=pending_order_ids, rate_override=rate_override
            )

    return {
        "invoiced": invoiced,
        "skipped_no_card": skipped_no_card,
        "skipped_no_rate": skipped_no_rate,
        "skipped_no_profile": skipped_no_profile,
        "failed_dm": failed_dm,
    }


def _mark_symbol(payment_mark: str | None) -> str:
    if payment_mark == "verified":
        return "✅"
    if payment_mark == "rejected":
        return "❌"
    return "▫️"


def _build_confirm_caption(product: Product, orders: list[Order]) -> str:
    lines = [f"✅ <b>{product.title}</b> - سفارش‌های تاییدشده:", ""]
    for o in orders:
        who = f"@{o.username}" if o.username else (o.full_name or "کاربر ناشناس")
        lines.append(f"{_mark_symbol(o.payment_mark)} {who}")
    return "\n".join(lines)


async def _post_confirmations_by_product(invoiced_orders: list[Order], bot) -> None:
    """
    بعد از تایید موفق، برای هر محصول یک پست (عکس محصول + لیست کسایی که همین الان
    تایید شدن) در کانال تاییدی‌ها می‌ذاره. آیدی پیام رو رو خودِ سفارش‌ها ذخیره
    می‌کنه تا بعداً (وقتی تو گروه کارت روی تیک/ضربدر زده میشه) بشه این پیام رو
    ویرایش کرد.
    """
    import json as _json

    from config import CONFIRM_CHANNEL_ID

    if not CONFIRM_CHANNEL_ID:
        logger.warning(
            "CONFIRM_CHANNEL_ID تنظیم نشده (یا صفره)؛ پست تاییدی برای هیچ محصولی ارسال نمیشه."
        )
        return

    by_product: dict[int, list[Order]] = {}
    for o in invoiced_orders:
        by_product.setdefault(o.product_id, []).append(o)

    async with async_session() as session:
        for product_id, orders in by_product.items():
            product = await session.get(Product, product_id)
            if product is None or product.is_freight:
                # فقط باربری و هزینه‌ی ارسال (is_freight=True) نباید به کانال تاییدِ
                # محصولات پست بشن؛ فاکتورهای دستیِ کالای فروشگاه (is_misc ولی نه
                # is_freight) چون خودِ فروشگاه تهیه‌شون کرده، باید مثل بقیه پست بشن
                continue

            caption = _build_confirm_caption(product, orders)

            try:
                images = _json.loads(product.images) if product.images else []
            except Exception:
                images = []

            try:
                if images:
                    sent = await bot.send_photo(CONFIRM_CHANNEL_ID, images[0], caption=caption, parse_mode="HTML")
                else:
                    sent = await bot.send_message(CONFIRM_CHANNEL_ID, caption, parse_mode="HTML")
            except Exception:
                logger.exception(
                    "ارسال پست تاییدی به CONFIRM_CHANNEL_ID=%s برای محصول #%s شکست خورد",
                    CONFIRM_CHANNEL_ID,
                    product_id,
                )
                continue

            for o in orders:
                fresh_order = await session.get(Order, o.id)
                if fresh_order is not None:
                    fresh_order.confirm_message_id = sent.message_id
            await session.commit()


async def set_payment_mark(order_ids: list[int], mark: str) -> list[Order]:
    """mark یکی از 'verified' یا 'rejected' هست - برای دکمه‌های تیک/ضربدر تو گروه کارت."""
    async with async_session() as session:
        updated = []
        for order_id in order_ids:
            order = await session.get(Order, order_id)
            if order is None:
                continue
            order.payment_mark = mark
            updated.append(order)
        await session.commit()
        for o in updated:
            await session.refresh(o)
        return updated


async def refresh_confirm_message(bot, confirm_message_id: int) -> None:
    """بعد از تغییر payment_mark، پستِ مربوطه تو کانال تاییدی‌ها رو با تیک/ضربدر جدید آپدیت می‌کنه."""
    from config import CONFIRM_CHANNEL_ID

    if not CONFIRM_CHANNEL_ID:
        return

    async with async_session() as session:
        result = await session.execute(
            select(Order).where(Order.confirm_message_id == confirm_message_id)
        )
        orders = list(result.scalars().all())
        if not orders:
            return

        product = await session.get(Product, orders[0].product_id)
        if product is None:
            return

        caption = _build_confirm_caption(product, orders)

    import json as _json

    try:
        images = _json.loads(product.images) if product.images else []
    except Exception:
        images = []

    try:
        if images:
            await bot.edit_message_caption(
                chat_id=CONFIRM_CHANNEL_ID, message_id=confirm_message_id, caption=caption, parse_mode="HTML"
            )
        else:
            await bot.edit_message_text(
                chat_id=CONFIRM_CHANNEL_ID, message_id=confirm_message_id, text=caption, parse_mode="HTML"
            )
    except Exception:
        logger.exception("آپدیت پست تاییدی (message_id=%s) شکست خورد", confirm_message_id)


async def find_invoiced_orders_by_message(user_id: int, invoice_message_id: int) -> list[Order]:
    """پیدا کردن سفارش‌هایی که فاکتورشون همین پیام بوده - برای تطبیق رسیدِ ریپلای‌شده."""
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(
                Order.user_id == user_id,
                Order.invoice_message_id == invoice_message_id,
                Order.stage == STAGE_INVOICE_SENT,
            )
        )
        return list(result.scalars().all())


async def delete_orders(order_ids: list[int]) -> int:
    """
    سفارش‌های داده‌شده رو کاملاً از دیتابیس حذف می‌کنه (نه فقط لغو/cancelled).
    برای دکمه‌ی «❌ رد کردن» تو لیست تاییدِ ادمین استفاده میشه.
    """
    async with async_session() as session:
        deleted = 0
        for order_id in order_ids:
            order = await session.get(Order, order_id)
            if order is None:
                continue
            await session.delete(order)
            deleted += 1
        await session.commit()
        return deleted


async def mark_orders_paid(order_ids: list[int]) -> list[Order]:
    async with async_session() as session:
        updated = []
        for order_id in order_ids:
            order = await session.get(Order, order_id)
            if order is None:
                continue
            order.payment_status = "paid"
            order.stage = STAGE_RECEIPT_SENT
            updated.append(order)
        await session.commit()
        for o in updated:
            await session.refresh(o)
        return updated


# ==================== فاکتورهای پرداخت‌نشده (منتظر رسید) و جریمه ====================

async def get_unpaid_invoice_groups() -> list[dict]:
    """
    سفارش‌های فعالی که هنوز پول‌شون قطعی نشده رو بر اساس (کاربر، آیدی پیامِ فاکتور)
    گروه‌بندی می‌کنه - چون معمولاً چند سفارش با یک فاکتورِ واحد ارسال میشن. دو حالت
    اینجا «پرداخت‌نشده» حساب میشه:
      ۱) فاکتور ارسال شده ولی هنوز هیچ رسیدی براش نیومده (stage == STAGE_INVOICE_SENT)
      ۲) رسیدش ارسال شده ولی توسط تیم کارت رد شده (stage == STAGE_RECEIPT_SENT و payment_mark == 'rejected')

    هر آیتم خروجی: {user_id, invoice_message_id, orders, total, rejected}
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order)
            .where(
                Order.status == "active",
                (Order.stage == STAGE_INVOICE_SENT)
                | ((Order.stage == STAGE_RECEIPT_SENT) & (Order.payment_mark == "rejected")),
            )
            .order_by(Order.user_id, Order.invoice_message_id, Order.id)
        )
        orders = list(result.scalars().all())

    groups: dict[tuple[int, int | None], list[Order]] = {}
    for o in orders:
        key = (o.user_id, o.invoice_message_id)
        groups.setdefault(key, []).append(o)

    result_list = []
    for (user_id, invoice_message_id), group_orders in groups.items():
        total = sum((o.invoiced_amount or 0) + (o.penalty_amount or 0) for o in group_orders)
        rejected = any(o.payment_mark == "rejected" for o in group_orders)
        result_list.append(
            {
                "user_id": user_id,
                "invoice_message_id": invoice_message_id,
                "orders": group_orders,
                "total": total,
                "rejected": rejected,
            }
        )

    result_list.sort(key=lambda g: max(o.id for o in g["orders"]), reverse=True)
    return result_list


async def get_invoice_group(user_id: int, invoice_message_id: int) -> dict | None:
    for group in await get_unpaid_invoice_groups():
        if group["user_id"] == user_id and group["invoice_message_id"] == invoice_message_id:
            return group
    return None


async def apply_penalty_and_resend_invoice(
    user_id: int, invoice_message_id: int, penalty_amount: float, bot
) -> dict:
    """
    یک جریمه به فاکتورِ پرداخت‌نشده‌ی این کاربر اضافه می‌کنه: فاکتور قبلی (در صورت
    امکان) از پیویش پاک میشه و یک فاکتور جدید، با احتساب جریمه، جایگزینش میشه.

    خروجی: {ok, total} یا {ok: False, reason}.
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(
                Order.status == "active",
                Order.user_id == user_id,
                Order.invoice_message_id == invoice_message_id,
                (Order.stage == STAGE_INVOICE_SENT)
                | ((Order.stage == STAGE_RECEIPT_SENT) & (Order.payment_mark == "rejected")),
            )
        )
        orders = list(result.scalars().all())
        if not orders:
            return {"ok": False, "reason": "not_found"}

        card = await session.get(PaymentCard, orders[0].card_id) if orders[0].card_id else None

        # جریمه رو (جمع‌شونده با جریمه‌های قبلی همین فاکتور) روی اولین سفارشِ
        # گروه ذخیره می‌کنیم؛ محاسبه‌ی مبلغ کل از مجموع همه‌ی سفارش‌های گروه انجام میشه
        orders[0].penalty_amount = (orders[0].penalty_amount or 0) + penalty_amount

        products_cache: dict[int, Product | None] = {}
        lines = ["🧾 <b>فاکتور خرید (اصلاح‌شده)</b>", ""]
        subtotal = 0.0
        for o in orders:
            if o.product_id not in products_cache:
                products_cache[o.product_id] = await session.get(Product, o.product_id)
            product = products_cache[o.product_id]
            amount = o.invoiced_amount or 0
            subtotal += amount
            title = product.title if product else "کالا"
            lines.append(f"• {title} — {amount:,.0f} تومان")

        total_penalty = sum(o.penalty_amount or 0 for o in orders)
        if total_penalty:
            lines.append(f"• ⚠️ جریمه — {total_penalty:,.0f} تومان")

        total = subtotal + total_penalty
        lines += ["", f"💰 مبلغ قابل پرداخت: {total:,.0f} تومان"]
        if card:
            lines.append("")
            lines.append(f"💳 شماره کارت: <code>{card.card_number}</code>")
            if card.holder_name:
                lines.append(f"👤 به نام: {card.holder_name}")
        lines += ["", "✅ بعد از واریز، لطفاً عکسِ رسید رو دقیقاً روی همین پیام Reply کنید و بفرستید."]
        text = "\n".join(lines)

        try:
            await bot.delete_message(user_id, invoice_message_id)
        except Exception:
            logger.warning(
                "حذف فاکتور قدیمی (user_id=%s, message_id=%s) ممکن نشد؛ فاکتور جدید همچنان ارسال میشه",
                user_id,
                invoice_message_id,
            )

        try:
            sent = await bot.send_message(user_id, text, parse_mode="HTML")
        except Exception:
            logger.exception("ارسال فاکتورِ اصلاح‌شده به user_id=%s شکست خورد", user_id)
            await session.commit()
            return {"ok": False, "reason": "send_failed"}

        for o in orders:
            o.invoice_message_id = sent.message_id
            o.stage = STAGE_INVOICE_SENT
            o.payment_mark = None

        await session.commit()
        return {"ok": True, "total": total}