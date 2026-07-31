from datetime import datetime, timezone

from sqlalchemy import select

from db import async_session
from models.shipping_cost import ShippingCost

# روش‌هایی که هزینه‌شون از قبل توسط ادمین تنظیم میشه (نه هر بار دستی)
CONFIGURABLE_METHODS = ["پست", "ماهکس"]


async def upsert_cost(method: str, price: float) -> ShippingCost:
    async with async_session() as session:
        result = await session.execute(select(ShippingCost).where(ShippingCost.method == method))
        row = result.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if row:
            row.price = price
            row.updated_at = now
        else:
            row = ShippingCost(method=method, price=price, updated_at=now)
            session.add(row)
        await session.commit()
        await session.refresh(row)
        return row


async def get_cost(method: str) -> float | None:
    async with async_session() as session:
        result = await session.execute(select(ShippingCost).where(ShippingCost.method == method))
        row = result.scalar_one_or_none()
        return row.price if row else None


async def get_all_costs() -> dict[str, ShippingCost]:
    async with async_session() as session:
        result = await session.execute(select(ShippingCost))
        return {row.method: row for row in result.scalars().all()}


def format_costs_message(costs: dict[str, ShippingCost]) -> str:
    lines = ["📮 هزینه‌ی روش‌های ارسال:\n"]
    for method in CONFIGURABLE_METHODS:
        row = costs.get(method)
        if row is None:
            lines.append(f"• {method}: هنوز تنظیم نشده")
        else:
            updated = row.updated_at.strftime("%Y-%m-%d %H:%M") if row.updated_at else "-"
            lines.append(f"• {method}: {row.price:,.0f} تومان (آخرین بروزرسانی: {updated})")
    return "\n".join(lines)