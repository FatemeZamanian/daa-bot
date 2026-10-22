from datetime import datetime, timezone

from sqlalchemy import select

from db import async_session
from models.app_setting import AppSetting
from models.payment_card import PaymentCard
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


# ==================== کارتِ هزینه‌ی ارسال ====================

SHIPPING_CARD_KEY = "shipping_card_id"


async def get_shipping_card_id() -> int | None:
    """شناسه‌ی کارتی که ادمین برای هزینه‌ی ارسال تعیین کرده (None = تعیین نشده)."""
    async with async_session() as session:
        row = await session.get(AppSetting, SHIPPING_CARD_KEY)
        if row is None or not row.value:
            return None
        try:
            return int(row.value)
        except ValueError:
            return None


async def set_shipping_card_id(card_id: int | None) -> None:
    """card_id=None یعنی برگرد به حالت پیش‌فرض (اولین کارت فعال)."""
    async with async_session() as session:
        row = await session.get(AppSetting, SHIPPING_CARD_KEY)
        if row is None:
            row = AppSetting(key=SHIPPING_CARD_KEY, value=None)
            session.add(row)
        row.value = str(card_id) if card_id is not None else None
        await session.commit()


async def get_shipping_card() -> PaymentCard | None:
    """
    کارتی که فاکتورِ هزینه‌ی ارسال به اون واریز میشه: کارتِ تعیین‌شده توسط ادمین
    (اگه هنوز فعاله)، وگرنه اولین کارتِ فعال. اگه هیچ کارت فعالی نباشه None.
    """
    async with async_session() as session:
        configured = await get_shipping_card_id()
        if configured is not None:
            card = await session.get(PaymentCard, configured)
            if card is not None and card.is_active:
                return card
        result = await session.execute(
            select(PaymentCard).where(PaymentCard.is_active.is_(True)).order_by(PaymentCard.id)
        )
        return result.scalars().first()
