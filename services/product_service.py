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


async def create_product(
    title: str,
    description: str | None,
    price: float,
    currency: str,
    max_orders: int,
    images: list[str],
    colors: list[str] | None = None,
    sizes: list[str] | None = None,
    scheduled_at: datetime | None = None,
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
            scheduled_at=scheduled_at,
        )
        session.add(product)
        await session.commit()
        await session.refresh(product)
        return product


async def get_product(product_id: int) -> Product | None:
    async with async_session() as session:
        return await session.get(Product, product_id)


async def get_all_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(select(Product).order_by(Product.id.desc()))
        return list(result.scalars().all())


async def get_posted_products() -> list[Product]:
    async with async_session() as session:
        result = await session.execute(
            select(Product).where(Product.posted.is_(True)).order_by(Product.id.desc())
        )
        return list(result.scalars().all())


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


def build_caption(product: Product, buyers: list[str] | None = None) -> str:
    lines = [f"🛍 <b>{product.title}</b>", ""]
    if product.description:
        lines.append(product.description)
        lines.append("")
    
    symbol = get_currency_symbol(product.currency)
    lines.append(f"💰 قیمت: {product.price:,.0f} {symbol}")

    colors = get_colors(product)
    sizes = get_sizes(product)
    if colors:
        lines.append(f"🎨 رنگ‌بندی: {', '.join(colors)}")
    if sizes:
        lines.append(f"📏 سایزبندی: {', '.join(sizes)}")

    lines.append("")
    if buyers:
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
        handle = f"@{o.username}" if o.username else (o.full_name or str(o.user_id))
        options = []
        if o.color:
            options.append(o.color)
        if o.size:
            options.append(o.size)
        if options:
            handle += f" — {' / '.join(options)}"
        buyers.append(f"{i}. {handle}")
    return build_caption(product, buyers)

async def post_to_group(bot: Bot, product: Product):
    from config import GROUP_ID
    from keyboards.orders import product_order_keyboard

    images = get_images(product)
    caption = build_caption(product)
    
    colors = get_colors(product)
    sizes = get_sizes(product)
    keyboard = product_order_keyboard(product.id, colors, sizes)

    if images:
        if len(images) == 1:
            await bot.send_photo(GROUP_ID, images[0])
        else:
            from aiogram.types import InputMediaPhoto
            media = [InputMediaPhoto(media=img) for img in images]
            await bot.send_media_group(GROUP_ID, media=media)
        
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
    return sent


async def restore_order_buttons(bot: Bot) -> None:
    from config import GROUP_ID
    from keyboards.orders import product_order_keyboard

    for product in await get_posted_products():
        if not product.group_message_id:
            continue
        
        colors = get_colors(product)
        sizes = get_sizes(product)
        keyboard = product_order_keyboard(product.id, colors, sizes)
            
        try:
            await bot.edit_message_reply_markup(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                reply_markup=keyboard,
            )
        except Exception:
            continue
    from config import GROUP_ID
    from keyboards.orders import product_order_keyboard

    for product in await get_posted_products():
        if not product.group_message_id:
            continue
        
        colors = get_colors(product)
        sizes = get_sizes(product)
        keyboard = product_order_keyboard(product.id, colors, sizes)
            
        try:
            await bot.edit_message_reply_markup(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                reply_markup=keyboard,
            )
        except Exception:
            continue
    from config import GROUP_ID
    from keyboards.orders import product_order_keyboard

    for product in await get_posted_products():
        if not product.group_message_id:
            continue
        
        colors = get_colors(product)
        sizes = get_sizes(product)
        keyboard = product_order_keyboard(product.id, colors, sizes)
            
        try:
            await bot.edit_message_reply_markup(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                reply_markup=keyboard,
            )
        except Exception:
            continue
    """دکمه‌ی سفارش همه‌ی پست‌های قدیمیِ ثبت‌شده را دوباره روی پیام محصول اعمال می‌کند."""
    from config import GROUP_ID
    from keyboards.orders import product_options_keyboard, order_start_keyboard

    for product in await get_posted_products():
        if not product.group_message_id:
            continue
        
        colors = get_colors(product)
        sizes = get_sizes(product)
        if colors or sizes:
            keyboard = product_options_keyboard(product.id, colors, sizes)
        else:
            keyboard = order_start_keyboard(product.id)
            
        try:
            await bot.edit_message_reply_markup(
                chat_id=GROUP_ID,
                message_id=product.group_message_id,
                reply_markup=keyboard,
            )
        except Exception:
            continue