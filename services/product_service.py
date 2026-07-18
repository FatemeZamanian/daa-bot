import json
from datetime import datetime

from aiogram import Bot
from aiogram.types import InputMediaPhoto
from sqlalchemy import select

from db import async_session
from models.product import Product


async def create_product(
    title: str,
    description: str | None,
    price: float,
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
    lines.append(f"💰 قیمت: {product.price:,.0f} تومان")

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


async def post_to_group(bot: Bot, product: Product):
    """عکس‌ها رو ارسال می‌کنه و بعد یک پیام متنی با دکمه شیشه‌ای «ثبت سفارش» در گروه می‌ذاره."""
    from config import GROUP_ID
    from keyboards.orders import order_start_keyboard

    images = get_images(product)
    if len(images) == 1:
        await bot.send_photo(GROUP_ID, images[0])
    elif images:
        # sendMediaGroup فقط با ۲ تا ۱۰ آیتم کار می‌کنه
        media = [InputMediaPhoto(media=file_id) for file_id in images]
        await bot.send_media_group(GROUP_ID, media)

    caption = build_caption(product)
    sent = await bot.send_message(
        GROUP_ID, caption, parse_mode="HTML", reply_markup=order_start_keyboard(product.id)
    )
    await mark_posted(product.id, sent.message_id)
    return sent
