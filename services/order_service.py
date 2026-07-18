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
    اگر همین کاربر قبلا همین محصول با همین رنگ/سایز رو سفارش داده باشه، None برمی‌گردونه.
    """
    async with async_session() as session:
        existing = await session.execute(
            select(Order).where(
                Order.product_id == product_id,
                Order.user_id == user_id,
                Order.color == color,
                Order.size == size,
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


async def get_orders_for_product(product_id: int) -> list[Order]:
    async with async_session() as session:
        result = await session.execute(
            select(Order).where(Order.product_id == product_id).order_by(Order.id)
        )
        return list(result.scalars().all())