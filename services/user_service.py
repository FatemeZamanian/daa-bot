import logging

from sqlalchemy import func, select, update

from db import async_session
from models.user import BotUser

logger = logging.getLogger(__name__)


async def get_user(user_id: int) -> BotUser | None:
    async with async_session() as session:
        return await session.get(BotUser, user_id)


async def find_by_username(username: str) -> BotUser | None:
    """
    پیدا کردن کاربر از روی یوزرنیم (بدون @، case-insensitive).
    فقط بین کاربرایی که حداقل یک‌بار /start زدن جستجو می‌کنه.

    نسخه‌ی قبل از ilike استفاده می‌کرد؛ در ilike کاراکترِ «_» (که تو یوزرنیم تلگرام رایجه) یعنی
    «هر کاراکتری»، پس «ali_reza» با «aliXreza» هم match می‌شد و scalar_one_or_none با دو نتیجه
    exception می‌داد و کلِ فلوی صدور فاکتور می‌پرید. حالا مقایسه‌ی دقیقِ lower() انجام میشه.
    اگه (به‌خاطر دست‌به‌دست‌شدنِ یک یوزرنیم بین دو نفر) بیش از یک کاربر match بشه، به‌جای حدس‌زدن
    None برمی‌گردونه تا فاکتور اشتباهی برای یک نفرِ دیگه نره.
    """
    username = (username or "").strip().lstrip("@").lower()
    if not username:
        return None
    async with async_session() as session:
        result = await session.execute(
            select(BotUser).where(func.lower(BotUser.username) == username)
        )
        users = list(result.scalars().all())
    if len(users) > 1:
        logger.warning("یوزرنیم @%s به بیش از یک کاربر تعلق داره؛ برای جلوگیری از اشتباه، نتیجه None شد", username)
        return None
    return users[0] if users else None


async def _release_username(session, user_id: int, username: str | None) -> None:
    """
    یوزرنیمِ تلگرام هم‌زمان فقط مال یک نفره. اگه کاربرِ فعلی این یوزرنیم رو دارد، ردیف‌های قدیمیِ
    آدم‌های دیگه با همین یوزرنیم کهنه‌ان (یوزرنیم رو رها کردن)؛ پاکشون می‌کنیم تا بعداً
    فاکتور به شخصِ اشتباه نره و جستجوی یوزرنیم مبهم نشه.
    """
    if not username:
        return
    await session.execute(
        update(BotUser)
        .where(func.lower(BotUser.username) == username.lower(), BotUser.user_id != user_id)
        .values(username=None)
    )


async def register_start(user_id: int, username: str | None, full_name: str | None) -> BotUser:
    """موقع /start صدا زده میشه. یعنی از این لحظه به بعد این کاربر «شناخته‌شده»‌ست."""
    async with async_session() as session:
        await _release_username(session, user_id, username)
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
        await _release_username(session, user_id, username)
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
