from sqlalchemy import select

from db import async_session
from models.payment_card import PaymentCard


async def create_card(title: str, card_number: str, chat_id: int, holder_name: str | None = None) -> PaymentCard:
    async with async_session() as session:
        card = PaymentCard(
            title=title,
            card_number=card_number,
            holder_name=holder_name,
            chat_id=chat_id,
        )
        session.add(card)
        await session.commit()
        await session.refresh(card)
        return card


async def get_card(card_id: int) -> PaymentCard | None:
    async with async_session() as session:
        return await session.get(PaymentCard, card_id)


async def get_active_cards() -> list[PaymentCard]:
    async with async_session() as session:
        result = await session.execute(
            select(PaymentCard).where(PaymentCard.is_active.is_(True)).order_by(PaymentCard.id)
        )
        return list(result.scalars().all())


async def get_all_cards() -> list[PaymentCard]:
    async with async_session() as session:
        result = await session.execute(select(PaymentCard).order_by(PaymentCard.id))
        return list(result.scalars().all())


async def set_card_active(card_id: int, is_active: bool) -> PaymentCard | None:
    async with async_session() as session:
        card = await session.get(PaymentCard, card_id)
        if card is None:
            return None
        card.is_active = is_active
        await session.commit()
        await session.refresh(card)
        return card


def format_card(card: PaymentCard) -> str:
    status = "🟢 فعال" if card.is_active else "🔴 غیرفعال"
    lines = [
        f"💳 #{card.id} - {card.title} ({status})",
        f"شماره کارت: {card.card_number}",
    ]
    if card.holder_name:
        lines.append(f"صاحب کارت: {card.holder_name}")
    lines.append(f"گروه/کانال رسیدها: {card.chat_id}")
    return "\n".join(lines)
