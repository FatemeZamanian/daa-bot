from datetime import datetime, timezone

from sqlalchemy import select, update

from db import async_session
from models.shipping_request import ShippingRequest
from services import user_service


async def save_request(user_id: int, username: str | None, full_name: str, method: str) -> ShippingRequest:
    """هر کاربر فقط یک درخواستِ در انتظار داره؛ انتخابِ دوباره همون رو به‌روز می‌کنه."""
    user = await user_service.get_user(user_id)
    async with async_session() as session:
        result = await session.execute(
            select(ShippingRequest)
            .where(ShippingRequest.user_id == user_id, ShippingRequest.status == "pending")
        )
        row = result.scalars().first()
        if row is None:
            row = ShippingRequest(user_id=user_id, status="pending")
            session.add(row)
        row.username, row.full_name, row.method = username, full_name, method
        if user:
            row.real_name, row.phone, row.address = user.real_name, user.phone, user.address
        await session.commit()
        await session.refresh(row)
        return row


async def get_pending() -> list[ShippingRequest]:
    async with async_session() as session:
        result = await session.execute(
            select(ShippingRequest).where(ShippingRequest.status == "pending").order_by(ShippingRequest.id)
        )
        return list(result.scalars().all())


async def decide(request_id: int, status: str) -> ShippingRequest | None:
    """فقط درخواستِ در انتظار رو تغییر می‌ده؛ اگه قبلاً بررسی شده باشه None."""
    async with async_session() as session:
        result = await session.execute(
            update(ShippingRequest)
            .where(ShippingRequest.id == request_id, ShippingRequest.status == "pending")
            .values(status=status, decided_at=datetime.now(timezone.utc))
        )
        await session.commit()
        if result.rowcount == 0:
            return None
        return await session.get(ShippingRequest, request_id)
