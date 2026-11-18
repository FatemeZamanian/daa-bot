import asyncio
import logging

from aiogram.exceptions import TelegramRetryAfter
from sqlalchemy import func, select

from db import async_session
from models.order import Order
from models.product import Product
from models.payment_card import PaymentCard
from services import rate_service

# عنوانِ محصولِ فاکتورِ باربری (ساخته‌شده توسط ادمین)؛ فاکتورش بدون ردیفِ آیتم و با تیتر «فاکتور باربری» ارسال میشه
FREIGHT_PRODUCT_TITLE = "🚛 هزینه باربری"

logger = logging.getLogger(__name__)

# aiogram آپدیت‌ها رو هم‌زمان (هر کدوم تو یک task) پردازش می‌کنه؛ پس دو کلیکِ پشت‌سرهم (یا دو ادمین)
# می‌تونن هم‌زمان وارد «صدور فاکتور» بشن و برای یک سفارش دو فاکتور بفرستن. این قفل‌ها جلوی اون رو
# می‌گیرن (و داخلِ قفل، وضعیتِ سفارش‌ها دوباره از دیتابیس خونده میشه).
_invoice_lock = asyncio.Lock()
_receipt_lock = asyncio.Lock()
_create_lock = asyncio.Lock()  # ثبتِ سفارش (کنترلِ ظرفیت)؛ علاوه بر قفلِ ردیفِ Postgres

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

    async with _create_lock:
        async with async_session() as session:
            # قفلِ ردیفِ محصول تا دو کلیکِ هم‌زمان ظرفیت رو از max_orders رد نکنن (روی SQLite بی‌اثره)
            product = await session.get(Product, product_id, with_for_update=True)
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


async def _send_with_retry(send):
    """send یک تابعِ بدون‌آرگومان (coroutine factory) هست. اگه تلگرام Flood-limit داد، یک‌بار صبر و تکرار می‌کنیم."""
    try:
        return await send()
    except TelegramRetryAfter as e:
        await asyncio.sleep(min(e.retry_after + 1, 60))
        return await send()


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

    تغییرات نسبت به نسخه‌ی قبل:
      - کل عملیات زیرِ یک قفل اجرا میشه و وضعیتِ سفارش‌ها داخلِ قفل دوباره خونده میشه؛ پس
        دوبار زدنِ «تایید» (یا دو ادمین هم‌زمان) هیچ‌وقت دو فاکتور برای یک سفارش نمی‌فرسته.
      - بعد از ارسالِ هر فاکتور، همون لحظه commit میشه (نه آخرِ کار)؛ پس اگه وسطِ کار خطایی
        بیاد، مشتری‌هایی که فاکتور گرفتن تو دیتابیس هم ثبت شدن.

    خروجی یک dict با کلیدهای:
      - invoiced: لیست سفارش‌هایی که فاکتورشون با موفقیت ارسال شد
      - skipped_no_card: سفارش‌هایی که محصولشون هنوز کارتی انتخاب نشده
      - skipped_no_rate: سفارش‌هایی که نرخ ارزِ محصولشون ثبت نشده
      - failed_dm: لیست (user_id, orders) که ارسال پیوی باهاشون شکست خورده
    """
    import json as _json

    invoiced: list[Order] = []
    failed_dm: list[tuple[int, list]] = []
    skipped_no_card: list[Order] = []
    skipped_no_rate: list[Order] = []

    async with _invoice_lock:
        async with async_session() as session:
            orders: list[Order] = []
            for order_id in dict.fromkeys(order_ids):  # حذفِ تکراری‌ها با حفظِ ترتیب
                order = await session.get(Order, order_id)
                if order is None or order.status != "active" or order.stage != STAGE_SELECTED:
                    continue
                orders.append(order)

            groups: dict[tuple[int, int], list[dict]] = {}
            rate_cache: dict[str, float | None] = {}

            for order in orders:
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

            for (user_id, card_id), items in groups.items():
                card = await session.get(PaymentCard, card_id)
                if card is None:
                    skipped_no_card.extend(i["order"] for i in items)
                    continue

                total = sum(i["toman_price"] for i in items)

                freight_only = all(
                    i["product"].is_freight and i["product"].title == FREIGHT_PRODUCT_TITLE for i in items
                )
                lines = ["🧾 <b>فاکتور باربری</b>" if freight_only else "🧾 <b>فاکتور خرید</b>", ""]
                for i in items:
                    product = i["product"]
                    if freight_only:
                        continue
                    if i["rate_used"] is not None:
                        lines.append(
                            f"• {product.title}\n"
                            f"   قیمت: {product.price:,.0f} {product.currency} × نرخ {i['rate_used']:,.0f} "
                            f"= {i['toman_price']:,.0f} تومان"
                        )
                    else:
                        lines.append(f"• {product.title} — {i['toman_price']:,.0f} تومان")
                if not freight_only:
                    lines.append("")
                lines += [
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
                        sent = await _send_with_retry(
                            lambda: bot.send_photo(user_id, photo_id, caption=text, parse_mode="HTML")
                        )
                    else:
                        sent = await _send_with_retry(
                            lambda: bot.send_message(user_id, text, parse_mode="HTML")
                        )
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
                try:
                    await session.commit()
                except Exception:
                    # فاکتور برای مشتری رفته ولی ثبتش تو دیتابیس نشد؛ باید دستی بررسی بشه
                    logger.critical(
                        "فاکتور برای user_id=%s ارسال شد ولی commit شکست خورد (سفارش‌ها: %s)",
                        user_id,
                        [i["order"].id for i in items],
                        exc_info=True,
                    )
                    raise
                await asyncio.sleep(0.05)  # فاصله‌ی کوتاه برای رعایتِ سقفِ ارسالِ تلگرام (~۳۰ پیام در ثانیه)

    if invoiced:
        await _post_confirmations_by_product(invoiced, bot)

    return {
        "invoiced": invoiced,
        "skipped_no_card": skipped_no_card,
        "skipped_no_rate": skipped_no_rate,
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
    """
    mark یکی از 'verified' یا 'rejected' هست - برای دکمه‌های تیک/ضربدر تو گروه کارت.

    فقط سفارش‌های «فعال» و «رسید ارسال‌شده» (stage == 4) علامت می‌خورن. قبلاً این چک وجود
    نداشت و یک دکمه‌ی قدیمی/تکراری (مثلاً بعد از صدور مجدد فاکتور) می‌تونست سفارشی که اصلاً
    رسیدی نداره رو «✅ پرداخت‌شده» کنه و از بدهی حذفش کنه. خروجی فقط سفارش‌هایی هست که واقعاً
    تغییر کردن (لیست خالی یعنی دکمه کهنه بوده).
    """
    async with _receipt_lock:
        async with async_session() as session:
            updated = []
            for order_id in order_ids:
                order = await session.get(Order, order_id, with_for_update=True)
                if order is None or order.status != "active" or order.stage != STAGE_RECEIPT_SENT:
                    continue
                order.payment_mark = mark
                updated.append(order)
            await session.commit()
            for o in updated:
                await session.refresh(o)
            return updated


async def get_orders_by_invoice(user_id: int, invoice_message_id: int) -> list[Order]:
    """سفارش‌های «فعالِ» یک فاکتور (در هر مرحله‌ای) - برای دکمه‌های تایید/ردِ رسید که با شناسه‌ی فاکتور کار می‌کنن."""
    async with async_session() as session:
        result = await session.execute(
            select(Order)
            .where(
                Order.user_id == user_id,
                Order.invoice_message_id == invoice_message_id,
                Order.status == "active",
            )
            .order_by(Order.id)
        )
        return list(result.scalars().all())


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
    """پیدا کردن سفارش‌های «فعالِ» منتظرِ رسید که فاکتورشون همین پیام بوده (فقط خوندن، بدون تغییر)."""
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(
                Order.user_id == user_id,
                Order.invoice_message_id == invoice_message_id,
                Order.stage == STAGE_INVOICE_SENT,
                Order.status == "active",
            )
        )
        return list(result.scalars().all())


async def claim_invoice_for_receipt(user_id: int, invoice_message_id: int) -> list[Order]:
    """
    رسیدِ یک فاکتور رو به‌صورت «اتمیک» رزرو می‌کنه: سفارش‌های فعالِ منتظرِ رسید از مرحله‌ی ۳ به ۴ میرن و
    لیستشون برمی‌گرده. اگه هم‌زمان دو عکس (یا یک عکس + فایل) برای یک فاکتور برسه، فقط اولی لیست
    خالی‌نبوده برمی‌گیره؛ دومی [] می‌گیره. قبلاً هر دو رسید به گروه کارت فوروارد می‌شد.
    اگه فورواردِ رسید بعداً شکست بخوره، release_receipt_claim رو صدا بزن.
    """
    async with _receipt_lock:
        async with async_session() as session:
            result = await session.execute(
                select(Order)
                .where(
                    Order.user_id == user_id,
                    Order.invoice_message_id == invoice_message_id,
                    Order.stage == STAGE_INVOICE_SENT,
                    Order.status == "active",
                )
                .order_by(Order.id)
                .with_for_update()
            )
            orders = list(result.scalars().all())
            for o in orders:
                o.payment_status = "paid"  # ستونِ قدیمی؛ نگه‌داشته‌شده برای سازگاری (مثل mark_orders_paid)
                o.stage = STAGE_RECEIPT_SENT
            await session.commit()
            return orders


async def release_receipt_claim(order_ids: list[int]) -> None:
    """اگه فورواردِ رسید به گروه کارت شکست خورد، سفارش‌ها رو به «منتظر رسید» برمی‌گردونه تا مشتری دوباره بفرسته."""
    async with _receipt_lock:
        async with async_session() as session:
            for order_id in order_ids:
                order = await session.get(Order, order_id)
                if order is not None and order.stage == STAGE_RECEIPT_SENT and order.payment_mark is None:
                    order.stage = STAGE_INVOICE_SENT
                    order.payment_status = "invoiced"
            await session.commit()


async def delete_orders(order_ids: list[int]) -> int:
    """
    سفارش‌های «تایید‌نشده» (فعال و هنوز مرحله‌ی ۱) رو کاملاً از دیتابیس حذف می‌کنه (نه فقط لغو).
    برای دکمه‌ی «❌ رد کردن» تو لیست تاییدِ ادمین و پاک‌سازیِ سفارش‌های نیمه‌کاره استفاده میشه.

    قبلاً هر آیدی‌ای حذف می‌شد؛ یعنی یک انتخابِ کهنه (مثلاً سفارشی که بین همین فاصله فاکتور
    شده) می‌تونست یک سفارشِ فاکتورشده/پرداخت‌شده رو برای همیشه از دیتابیس پاک کنه.
    حالا سفارشِ فاکتورشده هیچ‌وقت با این تابع حذف نمیشه (برای اون‌ها از لغو استفاده کن).
    """
    async with async_session() as session:
        deleted = 0
        for order_id in order_ids:
            order = await session.get(Order, order_id)
            if order is None or order.status != "active" or order.stage != STAGE_SELECTED:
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


async def _void_old_invoice(bot, chat_id: int, message_id: int) -> None:
    """
    فاکتورِ قبلی رو از پیویِ مشتری حذف می‌کنه. تلگرام پیام‌های قدیمی‌تر از ۴۸ ساعت رو اجازه‌ی حذف
    نمیده؛ تو اون حالت پیام رو «باطل‌شده» ویرایش می‌کنیم تا مشتری روی فاکتورِ قدیمی (با مبلغِ قدیمی)
    پرداخت نکنه و رسید نفرسته.
    """
    try:
        await bot.delete_message(chat_id, message_id)
        return
    except Exception:
        logger.warning("حذف فاکتور قدیمی (chat=%s, message=%s) ممکن نشد؛ باطل‌شده ویرایش میشه", chat_id, message_id)
    void_text = "⛔ این فاکتور باطل شده؛ لطفاً از فاکتورِ جدیدی که ارسال شده استفاده کنید."
    try:
        await bot.edit_message_text(void_text, chat_id=chat_id, message_id=message_id)
        return
    except Exception:
        pass
    try:
        await bot.edit_message_caption(chat_id=chat_id, message_id=message_id, caption=void_text)
    except Exception:
        logger.warning("باطل‌کردنِ فاکتور قدیمی (chat=%s, message=%s) هم ممکن نشد", chat_id, message_id)


async def apply_penalty_and_resend_invoice(
    user_id: int, invoice_message_id: int, penalty_amount: float, bot
) -> dict:
    """
    یک جریمه به فاکتورِ پرداخت‌نشده‌ی این کاربر اضافه می‌کنه: فاکتور جدید (با احتساب جریمه) ارسال
    میشه و بعد فاکتورِ قبلی حذف/باطل میشه.

    ترتیبِ کار عمداً «اول ارسالِ فاکتور جدید، بعد تغییرِ دیتابیس، بعد حذفِ قدیمی»ه:
      - اگه ارسال شکست بخوره هیچ چیزی تغییر نمی‌کنه (نه جریمه ثبت میشه نه فاکتورِ قدیمی پاک میشه).
        قبلاً جریمه قبل از ارسال ذخیره می‌شد و با هر بارِ تلاشِ دوباره، دوباره اضافه می‌شد؛
        فاکتورِ قدیمی هم قبل از ارسالِ جدید حذف می‌شد و مشتری بدونِ فاکتور می‌موند.

    خروجی: {ok, total} یا {ok: False, reason: 'not_found' | 'send_failed'}.
    """
    async with _invoice_lock:
        async with async_session() as session:
            result = await session.execute(
                select(Order)
                .where(
                    Order.status == "active",
                    Order.user_id == user_id,
                    Order.invoice_message_id == invoice_message_id,
                    (Order.stage == STAGE_INVOICE_SENT)
                    | ((Order.stage == STAGE_RECEIPT_SENT) & (Order.payment_mark == "rejected")),
                )
                .order_by(Order.id)
                .with_for_update()
            )
            orders = list(result.scalars().all())
            if not orders:
                return {"ok": False, "reason": "not_found"}

            card = await session.get(PaymentCard, orders[0].card_id) if orders[0].card_id else None

            products_cache: dict[int, Product | None] = {}
            for o in orders:
                if o.product_id not in products_cache:
                    products_cache[o.product_id] = await session.get(Product, o.product_id)
            freight_only = all(
                products_cache[o.product_id] is not None
                and products_cache[o.product_id].title == FREIGHT_PRODUCT_TITLE
                for o in orders
            )

            # جریمه (جمع‌شونده با جریمه‌های قبلیِ همین فاکتور) - فعلاً فقط برای ساختنِ متن حساب میشه
            total_penalty = sum(o.penalty_amount or 0 for o in orders) + penalty_amount

            lines = ["🧾 <b>فاکتور باربری (اصلاح‌شده)</b>" if freight_only else "🧾 <b>فاکتور خرید (اصلاح‌شده)</b>", ""]
            subtotal = 0.0
            for o in orders:
                product = products_cache[o.product_id]
                amount = o.invoiced_amount or 0
                subtotal += amount
                if freight_only:
                    continue
                title = product.title if product else "کالا"
                lines.append(f"• {title} — {amount:,.0f} تومان")

            if total_penalty:
                lines.append(f"• ⚠️ جریمه — {total_penalty:,.0f} تومان")

            total = subtotal + total_penalty
            if not freight_only or total_penalty:
                lines.append("")
            lines.append(f"💰 مبلغ قابل پرداخت: {total:,.0f} تومان")
            if card:
                lines.append("")
                lines.append(f"💳 شماره کارت: <code>{card.card_number}</code>")
                if card.holder_name:
                    lines.append(f"👤 به نام: {card.holder_name}")
            lines += ["", "✅ بعد از واریز، لطفاً عکسِ رسید رو دقیقاً روی همین پیام Reply کنید و بفرستید."]
            text = "\n".join(lines)

            try:
                sent = await _send_with_retry(lambda: bot.send_message(user_id, text, parse_mode="HTML"))
            except Exception:
                logger.exception("ارسال فاکتورِ اصلاح‌شده به user_id=%s شکست خورد", user_id)
                return {"ok": False, "reason": "send_failed"}

            orders[0].penalty_amount = (orders[0].penalty_amount or 0) + penalty_amount
            for o in orders:
                o.invoice_message_id = sent.message_id
                o.stage = STAGE_INVOICE_SENT
                o.payment_mark = None
            try:
                await session.commit()
            except Exception:
                logger.critical(
                    "فاکتورِ اصلاح‌شده برای user_id=%s ارسال شد ولی commit شکست خورد (سفارش‌ها: %s)",
                    user_id,
                    [o.id for o in orders],
                    exc_info=True,
                )
                raise

    await _void_old_invoice(bot, user_id, invoice_message_id)
    return {"ok": True, "total": total}


async def reissue_rejected_invoice(order_ids: list[int], bot, penalty: float = 0) -> dict:
    """
    صدورِ مجددِ فاکتورِ یک رسیدِ ردشده (با جریمه‌ی اختیاری؛ penalty=0 یعنی بدون جریمه).
    فاکتورِ قبلی از پیویِ مشتری پاک میشه، فاکتورِ جدید (با همون مبالغ) براش ارسال
    میشه و سفارش‌ها به مرحله‌ی «منتظر رسید» برمی‌گردن تا مشتری بتونه رسیدِ جدید بفرسته.

    خروجی: {ok: True, total, user_id, confirm_message_ids}
           یا {ok: False, reason: 'not_rejected' | 'send_failed'}
    """
    async with async_session() as session:
        result = await session.execute(select(Order).where(Order.id.in_(order_ids)))
        orders = [
            o
            for o in result.scalars().all()
            if o.status == "active" and o.stage == STAGE_RECEIPT_SENT and o.payment_mark == "rejected"
        ]
        if not orders:
            return {"ok": False, "reason": "not_rejected"}
        user_id = orders[0].user_id
        invoice_message_id = orders[0].invoice_message_id
        confirm_message_ids = {o.confirm_message_id for o in orders if o.confirm_message_id}

    res = await apply_penalty_and_resend_invoice(user_id, invoice_message_id, penalty, bot)
    if not res.get("ok"):
        return res
    return {"ok": True, "total": res["total"], "user_id": user_id, "confirm_message_ids": confirm_message_ids}


# ==================== بدهی کاربران ====================
#
# تعریف بدهی (برای همه‌ی انواع فاکتور یکسانه: کالا، پک، کالای متفرقه، باربری،
# هزینه‌ی ارسال و جریمه - چون همه‌شون از مسیر Order می‌گذرن):
#
#   سفارشِ فعالی که فاکتورش صادر شده (stage >= STAGE_INVOICE_SENT) و رسیدش
#   هنوز «تایید» نشده (payment_mark != 'verified').
#
# یعنی این حالت‌ها همه «بدهی» حساب میشن:
#   - فاکتور صادر شده و هنوز رسیدی نیومده
#   - رسید ارسال شده ولی هنوز کسی تاییدش نکرده
#   - رسید رد شده
# و فقط وقتی از بدهی خارج میشه که رسید تایید (✅) بشه یا ادمین سفارش رو لغو کنه.
# بدهی هیچ‌جا ذخیره نمیشه و همیشه از روی همین شرط محاسبه میشه، پس هیچ‌وقت با
# واقعیت ناهماهنگ نمیشه (مثلاً اگه تیمِ کارت بعداً ✅ رو به ❌ تغییر بده).

DEBT_STATUS_WAITING_RECEIPT = "waiting_receipt"
DEBT_STATUS_WAITING_VERIFY = "waiting_verify"
DEBT_STATUS_REJECTED = "rejected"

DEBT_STATUS_LABELS = {
    DEBT_STATUS_WAITING_RECEIPT: "⏳ منتظر ارسال رسید",
    DEBT_STATUS_WAITING_VERIFY: "🕵️ رسید ارسال شده - در انتظار تایید",
    DEBT_STATUS_REJECTED: "❌ رسید رد شده",
}


def _debt_condition():
    """شرطِ SQL «این سفارش بدهی حساب میشه»."""
    return (
        (Order.status == "active")
        & (Order.stage >= STAGE_INVOICE_SENT)
        & ((Order.payment_mark.is_(None)) | (Order.payment_mark != "verified"))
    )


def _debt_status(orders: list[Order]) -> str:
    if any(o.payment_mark == "rejected" for o in orders):
        return DEBT_STATUS_REJECTED
    if all(o.stage >= STAGE_RECEIPT_SENT for o in orders):
        return DEBT_STATUS_WAITING_VERIFY
    return DEBT_STATUS_WAITING_RECEIPT


def _group_debt_orders(orders: list[Order]) -> list[dict]:
    """سفارش‌های بدهکار رو بر اساس پیامِ فاکتور (یعنی هر فاکتور) گروه‌بندی می‌کنه."""
    groups: dict[tuple[int, int | None], list[Order]] = {}
    for o in orders:
        groups.setdefault((o.user_id, o.invoice_message_id), []).append(o)

    result = []
    for (user_id, invoice_message_id), group_orders in groups.items():
        total = sum((o.invoiced_amount or 0) + (o.penalty_amount or 0) for o in group_orders)
        result.append(
            {
                "user_id": user_id,
                "invoice_message_id": invoice_message_id,
                "orders": group_orders,
                "total": total,
                "status": _debt_status(group_orders),
            }
        )
    result.sort(key=lambda g: min(o.id for o in g["orders"]))
    return result


async def get_user_debt(user_id: int) -> dict:
    """
    بدهیِ یک کاربر.
    خروجی: {total, invoices} که invoices لیست فاکتورهای باز (هر کدوم: orders, total, status) هست.
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(Order.user_id == user_id, _debt_condition()).order_by(Order.id)
        )
        orders = list(result.scalars().all())

    invoices = _group_debt_orders(orders)
    return {"total": sum(g["total"] for g in invoices), "invoices": invoices}


async def get_all_debtors() -> list[dict]:
    """
    لیست همه‌ی کاربرانی که بدهی دارن، بیشترین بدهی اول.
    هر آیتم: {user_id, username, full_name, total, invoices}
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(_debt_condition()).order_by(Order.user_id, Order.id)
        )
        orders = list(result.scalars().all())

    by_user: dict[int, list[Order]] = {}
    for o in orders:
        by_user.setdefault(o.user_id, []).append(o)

    debtors = []
    for user_id, user_orders in by_user.items():
        invoices = _group_debt_orders(user_orders)
        latest = max(user_orders, key=lambda o: o.id)
        debtors.append(
            {
                "user_id": user_id,
                "username": latest.username,
                "full_name": latest.full_name,
                "total": sum(g["total"] for g in invoices),
                "invoices": invoices,
            }
        )
    debtors.sort(key=lambda d: d["total"], reverse=True)
    return debtors


async def get_debt_report_rows() -> list[dict]:
    """
    ردیف‌های فایل اکسلِ بدهی‌ها: هر فاکتورِ بازِ هر بدهکار یک ردیف.
    هر آیتم: {who, items, amount}
      who    = یوزرنیم (یا نام/آیدی اگه یوزرنیم نداره)
      items  = بابتِ چی (عنوان کالاها + جریمه، با «، » از هم جدا شدن)
      amount = مبلغ این فاکتور (تومان)
    مرتب‌سازی: بیشترین بدهیِ کل اول، و فاکتورهای هر نفر کنار هم.
    """
    async with async_session() as session:
        result = await session.execute(
            select(Order, Product)
            .join(Product, Order.product_id == Product.id)
            .where(_debt_condition())
            .order_by(Order.user_id, Order.id)
        )
        pairs = result.all()

    orders = [o for o, _ in pairs]
    titles = {o.id: p.title for o, p in pairs}

    rows = []
    user_totals: dict[int, float] = {}
    for group in _group_debt_orders(orders):
        first = group["orders"][0]
        if first.username:
            who = f"@{first.username}"
        elif first.full_name:
            who = first.full_name
        else:
            who = str(first.user_id)

        items = []
        for o in group["orders"]:
            variant = " / ".join(x for x in [o.color, o.size] if x)
            title = titles.get(o.id, "کالا")
            items.append(f"{title} ({variant})" if variant else title)
        if sum(o.penalty_amount or 0 for o in group["orders"]):
            items.append("جریمه")

        user_totals[group["user_id"]] = user_totals.get(group["user_id"], 0) + group["total"]
        rows.append(
            {"user_id": group["user_id"], "who": who, "items": "، ".join(items), "amount": group["total"]}
        )

    rows.sort(key=lambda r: (-user_totals[r["user_id"]], r["user_id"]))
    return rows


async def format_invoice_group_lines(group: dict) -> list[str]:
    """خطوطِ متنیِ یک فاکتورِ بدهکار (آیتم‌ها + جریمه + مبلغ + وضعیت) برای نمایش به مشتری/ادمین."""
    lines = []
    for o in group["orders"]:
        product = await session_get_product(o.product_id)
        title = product.title if product else "کالا"
        variant = " / ".join(x for x in [o.color, o.size] if x)
        variant_text = f" ({variant})" if variant else ""
        lines.append(f"• {title}{variant_text} — {(o.invoiced_amount or 0):,.0f} تومان")
    total_penalty = sum(o.penalty_amount or 0 for o in group["orders"])
    if total_penalty:
        lines.append(f"• ⚠️ جریمه — {total_penalty:,.0f} تومان")
    lines.append(f"💰 جمع این فاکتور: {group['total']:,.0f} تومان")
    lines.append(DEBT_STATUS_LABELS[group["status"]])
    return lines


async def session_get_product(product_id: int) -> Product | None:
    async with async_session() as session:
        return await session.get(Product, product_id)
