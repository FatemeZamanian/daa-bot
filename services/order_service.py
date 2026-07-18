from sqlalchemy import select

from db import async_session
from models.order import Order


async def create_order(
    product_id: int,
    user_id: int,
    username: str | None,
    full_name: str | None,
    color: str | None = None,
    size: str | None = None,
) -> Order | None:
    """
    یک سفارش جدید ثبت می‌کند.
    اگر همین کاربر قبلا همین محصول با همین رنگ/سایز رو (به‌صورت فعال) سفارش داده باشه، None برمی‌گردونه.
    """
    async with async_session() as session:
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
            return None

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
        return order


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
