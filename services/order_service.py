from sqlalchemy import func, select

from db import async_session
from models.order import Order
from models.product import Product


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
    وضعیت خروجی یکی از created، duplicate، sold_out یا expired است.
    """
    async with async_session() as session:
        product = await session.get(Product, product_id)
        if product is None:
            return None, "sold_out"

        from services.product_service import is_expired as product_is_expired

        if product_is_expired(product):
            return None, "expired"

        active_orders_count = await session.scalar(
            select(func.count())
            .select_from(Order)
            .where(Order.product_id == product_id, Order.status == "active")
        )
        if product.max_orders is not None and active_orders_count >= product.max_orders:
            return None, "sold_out"

        existing = await session.execute(
            select(Order).where(
                Order.product_id == product_id,
                Order.user_id == user_id,
                Order.color == color,
                Order.size == size,
                Order.status == "active",
            )
        )
        if existing.scalar_one_or_none():
            return None, "duplicate"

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
