import logging
import json
from datetime import datetime

from aiogram import Bot
from aiogram.types import InputMediaPhoto
from sqlalchemy import select

from db import async_session
from models.product import Product


# نگاشت واحد پولی به علامت
CURRENCY_SYMBOLS = {
    "تومان": "ت",
    "toman": "ت",
    "Toman": "ت",
    "TOMAN": "ت",
    "ریال": "﷼",
    "rial": "﷼",
    "Rial": "﷼",
    "RIAL": "﷼",
    "یورو": "€",
    "euro": "€",
    "Euro": "€",
    "EURO": "€",
    "دلار": "$",
    "dollar": "$",
    "Dollar": "$",
    "DOLLAR": "$",
    "usd": "$",
    "USD": "$",
    "پوند": "£",
    "pound": "£",
    "Pound": "£",
    "POUND": "£",
    "gbp": "£",
    "GBP": "£",
    "درهم": "AED",
    "درهم امارات": "AED",
    "dirham": "AED",
    "Dirham": "AED",
    "DIRHAM": "AED",
    "aed": "AED",
    "AED": "AED",
    "لیر": "₺",
    "لیره": "₺",
    "lira": "₺",
    "Lira": "₺",
    "LIRA": "₺",
    "try": "₺",
    "TRY": "₺",
}


def get_currency_symbol(currency: str | None) -> str:
    if not currency:
        return ""
    return CURRENCY_SYMBOLS.get(currency, currency)


logger = logging.getLogger(__name__)


async def create_product(
    title: str,
    description: str | None,
    price: float,
    currency: str,
    max_orders: int,
    images: list[str],
    colors: list[str] | None = None,
    sizes: list[str] | None = None,
    card_id: int | None = None,
    is_misc: bool = False,
    is_freight: bool = False,
    scheduled_at: datetime | None = None,
    expires_at: datetime | None = None,
) -> Product:
    async with async_session() as session:
        product = Product(
            title=title,
            description=description,
            price=price,
            currency=currency,
            max_orders=max_orders,
            images=json.dumps(images),
            colors=json.dumps(colors) if colors else None,
            sizes=json.dumps(sizes) if sizes else None,
            card_id=card_id,
            is_misc=is_misc,
            is_freight=is_freight,
            scheduled_at=scheduled_at,
            expires_at=expires_at,
        )
        session.add(product)
        await session.commit()
        await session.refresh(product)
        return product


async def update_product(product_id: int, **fields) -> Product | None:
    """به‌روزرسانی فیلدهای مجاز محصول. لیست‌ها (colors/sizes/images) به‌صورت JSON ذخیره می‌شن."""
    if not fields:
        return await get_product(product_id)

    async with async_session() as session:
        product = await session.get(Product, product_id)
        if product is None:
            return None

        for key in ("colors", "sizes", "images"):
            if key in fields:
                value = fields.pop(key)
                setattr(product, key, json.dumps(value) if value else None)

        for key, value in fields.items():
            if hasattr(product, key):
                setattr(product, key, value)

        await session.commit()
        await session.refresh(product)
        return product


async def format_product_admin(product: Product) -> str:
    """خلاصه مشخصات محصول برای پنل ادمین."""
    lines = [
        f"📦 {product.title}",
    ]
    if product.description:
        lines.append(f"📄 {product.description}")
    lines.append(f"💰 قیمت: {product.price:,.0f} {product.currency}")
    if product.max_orders:
        lines.append(f"👥 ظرفیت: {product.max_orders} نفر")
    else:
        lines.append("👥 ظرفیت: نامحدود")
    lines.append(
        "⛔ سفارش: غیرفعال‌شده توسط ادمین" if product.order_disabled else "✅ سفارش: فعال"
    )
    colors = get_colors(product)
    sizes = get_sizes(product)
    lines.append(f"🎨 رنگ‌ها: {', '.join(colors) if colors else '—'}")
    lines.append(f"📏 سایزها: {', '.join(sizes) if sizes else '—'}")

    if product.card_id:
        from services import card_service

        card = await card_service.get_card(product.card_id)
        lines.append(
            f"💳 کارت واریزی: {card.title} ({card.card_number})" if card else "💳 کارت واریزی: (حذف‌شده)"
        )
    else:
        lines.append("💳 کارت واریزی: — تنظیم نشده")

    if product.scheduled_at:
        lines.append(f"📌 زمان پست: {product.scheduled_at.strftime('%Y-%m-%d %H:%M')}")
    if product.expires_at:
        lines.append(f"⏰ مهلت سفارش: {product.expires_at.strftime('%Y-%m-%d %H:%M')}")
    status = "پست‌شده در گروه" if product.posted else "در صف ارسال"
    if product.posted and is_expired(product):
        status += " — منقضی"
    lines.append(f"وضعیت: {status}")
    return "\n".join(lines)


async def get_product(product_id: int) -> Product | None:
    async with async_session() as session:
        return await session.get(Product, product_id)


async def get_all_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(select(Product).order_by(Product.id.desc()))
        return list(result.scalars().all())


async def get_listed_products() -> list[Product]:
    """
    محصولاتی که تو «لیست محصولات» و «ویرایش محصول» ادمین نشون داده میشن.
    محصولات مخفیِ سیستمی (هزینه‌ی باربری، هزینه‌ی ارسال پست/ماهکس، کالای متفرقه و آیتم‌های پک)
    برای هر فاکتور خودکار ساخته میشن و فقط به‌عنوان رکوردِ فاکتور لازمن؛ نباید لیست رو شلوغ کنن.
    (پاک‌شون نکن: سفارش‌ها و بدهی‌ها بهشون وصلن.)
    """
    async with async_session() as session:
        result = await session.execute(
            select(Product)
            .where(Product.is_misc.is_(False), Product.is_freight.is_(False))
            .order_by(Product.id.desc())
        )
        return list(result.scalars().all())


async def get_live_products() -> list[Product]:
    """محصولاتی که پست شده‌اند و هنوز (از نظر زمانی) منقضی نشده‌اند - صرف‌نظر از
    غیرفعال‌بودنِ دستی یا تمام‌شدنِ ظرفیت؛ برای پنل «محصولات فعال» ادمین استفاده می‌شود."""
    async with async_session() as session:
        result = await session.execute(
            select(Product).where(Product.posted.is_(True)).order_by(Product.id.desc())
        )
        products = list(result.scalars().all())
    return [p for p in products if not is_expired(p)]


async def get_posted_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(
            select(Product).where(Product.posted.is_(True)).order_by(Product.id.desc())
        )
        return list(result.scalars().all())


async def get_available_products() -> list[Product]:
    """محصولات پست‌شده‌ای که هنوز موجودند و مهلت سفارش‌شان نگذشته است."""
    from services import order_service

    available = []
    for product in await get_posted_products():
        if is_expired(product) or product.order_disabled:
            continue
        if await order_service.is_sold_out(product.id):
            continue
        available.append(product)
    return available


async def get_unposted_scheduled_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(
            select(Product).where(Product.posted.is_(False), Product.scheduled_at.isnot(None))
        )
        return list(result.scalars().all())


async def mark_posted(product_id: int, message_id: int) -> None:
    async with async_session() as session:
        product = await session.get(Product, product_id)
        if product is None:
            return
        product.posted = True
        product.group_message_id = message_id
        await session.commit()


def get_images(product: Product) -> list[str]:
    return json.loads(product.images) if product.images else []


def get_colors(product: Product) -> list[str]:
    return json.loads(product.colors) if product.colors else []


def get_sizes(product: Product) -> list[str]:
    return json.loads(product.sizes) if product.sizes else []


def is_expired(product: Product) -> bool:
    """آیا مهلت ثبت سفارش این محصول تمام شده؟"""
    if product.expires_at is None:
        return False
    from services.scheduler import IRAN_TZ, now_local

    expires = product.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=IRAN_TZ)
    return now_local() >= expires


# سقفِ طولِ متنِ یک پیام در تلگرام ۴۰۹۶ کاراکتره؛ کمی کمتر نگه می‌داریم
TELEGRAM_TEXT_LIMIT = 4000


async def build_caption(product: Product, buyers: list[str] | None = None) -> str:
    """
    کپشنِ پستِ محصول. اگه لیستِ سفارش‌دهنده‌ها اونقدر بلند بشه که از سقفِ تلگرام رد بشه، انتهای لیست با
    «… و N نفر دیگر» کوتاه میشه. قبلاً در این حالت ویرایشِ پست خطا می‌داد (و بی‌صدا نادیده گرفته می‌شد)
    و لیستِ سفارش‌ها تو گروه دیگه به‌روز نمی‌شد.
    """
    text = await _build_caption_text(product, buyers)
    if len(text) <= TELEGRAM_TEXT_LIMIT or not buyers:
        return text

    lo, hi = 0, len(buyers)  # بزرگ‌ترین k که با buyers[:k] جا میشه
    while lo < hi:
        mid = (lo + hi + 1) // 2
        shown = buyers[:mid] + [f"… و {len(buyers) - mid} نفر دیگر"]
        if len(await _build_caption_text(product, shown)) <= TELEGRAM_TEXT_LIMIT:
            lo = mid
        else:
            hi = mid - 1
    return await _build_caption_text(product, buyers[:lo] + [f"… و {len(buyers) - lo} نفر دیگر"])


async def _build_caption_text(product: Product, buyers: list[str] | None = None) -> str:
    lines = [f"🛍 <b>{product.title}</b>", ""]
    if product.description:
        lines.append(product.description)
        lines.append("")

    symbol = get_currency_symbol(product.currency)
    price_line = f"💰 قیمت: {product.price:,.0f} {symbol}"

    if product.currency != "تومان":
        from services import rate_service

        rate = await rate_service.get_rate(product.currency)
        if rate is not None:
            toman_price = product.price * rate
            price_line += f" (تقریباً {toman_price:,.0f} تومان)"

    lines.append(price_line)

    colors = get_colors(product)
    sizes = get_sizes(product)
    if colors:
        lines.append(f"🎨 رنگ‌بندی: {', '.join(colors)}")
    if sizes:
        lines.append(f"📏 سایزبندی: {', '.join(sizes)}")

    if product.expires_at:
        lines.append(f"⏰ مهلت سفارش تا: {product.expires_at.strftime('%Y-%m-%d %H:%M')}")

    lines.append("")
    if is_expired(product):
        lines.append("⛔ مهلت ثبت سفارش این محصول به پایان رسیده است.")
        if buyers:
            lines.append("")
            lines.append("✅ <b>سفارش‌دهندگان:</b>")
            lines.extend(buyers)
    elif product.order_disabled:
        lines.append("⛔ ثبت سفارش برای این محصول موقتاً غیرفعال شده است.")
        if buyers:
            lines.append("")
            lines.append("✅ <b>سفارش‌دهندگان:</b>")
            lines.extend(buyers)
    elif buyers:
        lines.append("✅ <b>سفارش‌دهندگان:</b>")
        lines.extend(buyers)
    else:
        lines.append("برای ثبت سفارش روی دکمه زیر بزنید 👇")

    return "\n".join(lines)


async def build_caption_with_buyers(product: Product) -> str:
    from services import order_service

    orders = await order_service.get_active_orders_for_product(product.id)
    buyers = []
    for i, o in enumerate(orders, start=1):
        handle = f"@{o.username}" if o.username else (o.full_name or "کاربر ناشناس")
        options = []
        if o.color:
            options.append(o.color)
        if o.size:
            options.append(o.size)
        if options:
            handle += f" — {' / '.join(options)}"
        buyers.append(f"{i}. {handle}")
    return await build_caption(product, buyers)

def order_keyboard_for_product(product: Product):
    """کیبورد سفارش؛ اگر مهلت گذشته یا سفارش‌گیری توسط ادمین غیرفعال شده باشه، None برمی‌گرداند تا دکمه‌ها حذف شوند."""
    if is_expired(product) or product.order_disabled:
        return None
    from keyboards.orders import product_order_keyboard

    return product_order_keyboard(product.id, get_colors(product), get_sizes(product))


async def post_to_group(bot: Bot, product: Product):
    from config import GROUP_ID

    images = get_images(product)
    photo_ids: list[int] = []
    caption = await build_caption_with_buyers(product)
    keyboard = order_keyboard_for_product(product)

    if images:
        if len(images) == 1:
            photo_ids = [(await bot.send_photo(GROUP_ID, images[0])).message_id]
        else:
            from aiogram.types import InputMediaPhoto
            media = [InputMediaPhoto(media=img) for img in images]
            photo_ids = [m.message_id for m in await bot.send_media_group(GROUP_ID, media=media)]
        
        sent = await bot.send_message(
            GROUP_ID, 
            caption, 
            parse_mode="HTML", 
            reply_markup=keyboard
        )
    else:
        sent = await bot.send_message(
            GROUP_ID, 
            caption, 
            parse_mode="HTML", 
            reply_markup=keyboard
        )

    await mark_posted(product.id, sent.message_id)
    await update_product(product.id, group_photo_ids=json.dumps(photo_ids))
    return sent


async def remove_from_group(bot: Bot, product: Product) -> bool:
    """پستِ محصول (متن و عکس‌ها) رو از گروه پاک می‌کنه. اگه متنِ پست پاک نشه False برمی‌گردونه."""
    from config import GROUP_ID

    if not product.group_message_id:
        return True
    try:
        await bot.delete_message(GROUP_ID, product.group_message_id)
    except Exception:
        logger.warning("پاک کردن پست محصول #%s از گروه شکست خورد", product.id, exc_info=True)
        return False
    for message_id in json.loads(product.group_photo_ids or "[]"):
        try:
            await bot.delete_message(GROUP_ID, message_id)
        except Exception:
            logger.warning("پاک کردن عکس محصول #%s شکست خورد", product.id, exc_info=True)
    await update_product(product.id, group_message_id=None, group_photo_ids=None)
    return True


async def restore_order_buttons(bot: Bot) -> None:
    """دکمه‌ی سفارش پست‌های فعال را اعمال می‌کند؛ برای منقضی‌شده‌ها دکمه را برمی‌دارد."""
    from config import GROUP_ID

    for product in await get_posted_products():
        if not product.group_message_id:
            continue

        keyboard = order_keyboard_for_product(product)

        try:
            await bot.edit_message_reply_markup(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                reply_markup=keyboard,
            )
        except Exception:
            continue