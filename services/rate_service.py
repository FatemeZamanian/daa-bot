from datetime import datetime, timezone

from sqlalchemy import select

from db import async_session
from models.exchange_rate import ExchangeRate


async def upsert_rate(currency: str, rate_to_toman: float) -> ExchangeRate:
    async with async_session() as session:
        result = await session.execute(
            select(ExchangeRate).where(ExchangeRate.currency == currency)
        )
        row = result.scalar_one_or_none()
        now = datetime.now(timezone.utc)
        if row:
            row.rate_to_toman = rate_to_toman
            row.updated_at = now
        else:
            row = ExchangeRate(
                currency=currency,
                rate_to_toman=rate_to_toman,
                updated_at=now,
            )
            session.add(row)
        await session.commit()
        await session.refresh(row)
        return row


async def get_all_rates() -> list[ExchangeRate]:
    async with async_session() as session:
        result = await session.execute(
            select(ExchangeRate).order_by(ExchangeRate.currency)
        )
        return list(result.scalars().all())


async def get_rate(currency: str) -> float | None:
    async with async_session() as session:
        result = await session.execute(
            select(ExchangeRate).where(ExchangeRate.currency == currency)
        )
        row = result.scalar_one_or_none()
        return row.rate_to_toman if row else None


def format_rates_message(rates: list[ExchangeRate], all_currencies: list[str] | None = None) -> str:
    """
    all_currencies: اگه داده بشه، ارزهایی که هنوز نرخ ندارن هم با «ثبت نشده» نشون داده میشن.
    """
    if not rates and not all_currencies:
        return "هنوز هیچ نرخی ثبت نشده است."

    by_currency = {r.currency: r for r in rates}
    order = list(all_currencies or []) + [c for c in by_currency if c not in (all_currencies or [])]

    lines = ["💱 نرخ ارز (به تومان):\n"]
    for currency in order:
        r = by_currency.get(currency)
        if r is None:
            lines.append(f"• ۱ {currency}: ثبت نشده")
            continue
        updated = r.updated_at.strftime("%Y-%m-%d %H:%M") if r.updated_at else "-"
        lines.append(f"• ۱ {currency} = {r.rate_to_toman:,.0f} تومان")
        lines.append(f"  آخرین بروزرسانی: {updated}")
    return "\n".join(lines)
