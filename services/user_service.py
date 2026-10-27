from sqlalchemy import select

from db import async_session
from models.user import BotUser


async def get_user(user_id: int) -> BotUser | None:
    async with async_session() as session:
        return await session.get(BotUser, user_id)


async def find_by_username(username: str) -> BotUser | None:
    """
    پیدا کردن کاربر از روی یوزرنیم (بدون @، case-insensitive).
    فقط بین کاربرایی که حداقل یک‌بار /start زدن جستجو می‌کنه.
    """
    username = username.lstrip("@")
    async with async_session() as session:
        result = await session.execute(
            select(BotUser).where(BotUser.username.ilike(username))
        )
        return result.scalar_one_or_none()


async def register_start(user_id: int, username: str | None, full_name: str | None) -> BotUser:
    """موقع /start صدا زده میشه. یعنی از این لحظه به بعد این کاربر «شناخته‌شده»‌ست."""
    async with async_session() as session:
        user = await session.get(BotUser, user_id)
        if user is None:
            user = BotUser(user_id=user_id, username=username, full_name=full_name)
            session.add(user)
        else:
            user.username = username
            user.full_name = full_name
        await session.commit()
        await session.refresh(user)
        return user


async def ensure_user(user_id: int, username: str | None, full_name: str | None) -> None:
    """
    ثبت/به‌روزرسانیِ کاربر وقتی توی پیوی با ربات تعامل می‌کنه (بدون نیاز به /start).
    چون کاربر خودش تو پیوی پیام داده، قطعاً میشه بهش پیوی داد.
    """
    async with async_session() as session:
        user = await session.get(BotUser, user_id)
        if user is None:
            session.add(BotUser(user_id=user_id, username=username, full_name=full_name))
        elif user.username != username or user.full_name != full_name:
            user.username = username
            user.full_name = full_name
        else:
            return
        await session.commit()


async def is_known(user_id: int) -> bool:
    """یعنی این کاربر حداقل یک‌بار به ربات /start زده و میشه بهش پیوی داد."""
    return await get_user(user_id) is not None


async def is_profile_completed(user_id: int) -> bool:
    user = await get_user(user_id)
    return bool(user and user.profile_completed)


async def complete_profile(user_id: int, real_name: str, address: str, phone: str) -> None:
    async with async_session() as session:
        user = await session.get(BotUser, user_id)
        if user is None:
            return
        user.real_name = real_name
        user.address = address
        user.phone = phone
        user.profile_completed = True
        await session.commit()
