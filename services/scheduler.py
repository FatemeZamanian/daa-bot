import asyncio
import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from aiogram import Bot

from services import product_service

logger = logging.getLogger(__name__)

IRAN_TZ = ZoneInfo("Asia/Tehran")

# اگه ادمین برای زمانِ پست/انقضا به‌جای فرمت تاریخ فقط «-» بفرسته، این مقادیرِ
# پیش‌فرض استفاده می‌شن تا کار ادمین راحت‌تر بشه
DEFAULT_POST_DELAY_MINUTES = 2
DEFAULT_EXPIRE_DELAY_HOURS = 24

# تسک‌های async در حال شمارش‌معکوس برای پست کردن هر محصول، به تفکیک product_id
_scheduled_tasks: dict[int, asyncio.Task] = {}
# تسک‌های به‌روزرسانی پیام بعد از انقضای مهلت سفارش
_expire_tasks: dict[int, asyncio.Task] = {}


def now_local() -> datetime:
    return datetime.now(IRAN_TZ)


def default_scheduled_at() -> datetime:
    """زمان پیش‌فرضِ پست در گروه: همین الان + ۲ دقیقه."""
    return now_local() + timedelta(minutes=DEFAULT_POST_DELAY_MINUTES)


def default_expires_at(scheduled_at: datetime) -> datetime:
    """مهلت پیش‌فرضِ ثبت سفارش: ۲۴ ساعت بعد از زمانِ پست."""
    return scheduled_at + timedelta(hours=DEFAULT_EXPIRE_DELAY_HOURS)


def parse_scheduled_time(text: str) -> datetime | None:
    """
    فرمت‌های پشتیبانی‌شده:
      - «امروز 18:30»
      - «فردا 09:00»
      - «2026-07-30 18:30» (تاریخ میلادی: YYYY-MM-DD HH:MM)
    زمان بر اساس تایم‌زون Asia/Tehran محاسبه میشه.
    """
    text = (text or "").strip()
    now = now_local()

    m = re.match(r"^(امروز|فردا)\s+(\d{1,2}):(\d{2})$", text)
    if m:
        day_word, hh, mm = m.groups()
        hh, mm = int(hh), int(mm)
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None
        target_date = now.date() if day_word == "امروز" else (now + timedelta(days=1)).date()
        return datetime.combine(target_date, datetime.min.time(), tzinfo=IRAN_TZ).replace(
            hour=hh, minute=mm
        )

    m2 = re.match(r"^(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})$", text)
    if m2:
        y, mo, d, hh, mm = map(int, m2.groups())
        try:
            return datetime(y, mo, d, hh, mm, tzinfo=IRAN_TZ)
        except ValueError:
            return None

    return None


async def _wait_and_post(bot: Bot, product_id: int, scheduled_at: datetime) -> None:
    delay = (scheduled_at - now_local()).total_seconds()
    if delay > 0:
        await asyncio.sleep(delay)

    try:
        product = await product_service.get_product(product_id)
        if product is None or product.posted:
            return
        # خطای موقتیِ تلگرام/شبکه نباید باعث بشه محصول تا ری‌استارتِ بعدیِ ربات اصلاً پست نشه
        for attempt in range(1, 4):
            try:
                await product_service.post_to_group(bot, product)
                break
            except Exception:
                if attempt == 3:
                    raise
                logger.warning("پست محصول #%s (تلاش %s از ۳) شکست خورد؛ دوباره تلاش میشه", product_id, attempt, exc_info=True)
                await asyncio.sleep(30 * attempt)
        if product.expires_at:
            expires_at = product.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=IRAN_TZ)
            schedule_product_expire(bot, product_id, expires_at)
        logger.info("محصول #%s با موفقیت در گروه پست شد", product_id)
    except Exception:
        logger.exception("پست کردن محصول #%s شکست خورد", product_id)
    finally:
        _scheduled_tasks.pop(product_id, None)


def schedule_product_post(bot: Bot, product_id: int, scheduled_at: datetime) -> None:
    existing = _scheduled_tasks.get(product_id)
    if existing and not existing.done():
        existing.cancel()
    _scheduled_tasks[product_id] = asyncio.create_task(_wait_and_post(bot, product_id, scheduled_at))


def cancel_scheduled_post(product_id: int) -> None:
    task = _scheduled_tasks.pop(product_id, None)
    if task and not task.done():
        task.cancel()


async def _wait_and_expire(bot: Bot, product_id: int, expires_at: datetime) -> None:
    delay = (expires_at - now_local()).total_seconds()
    if delay > 0:
        await asyncio.sleep(delay)

    try:
        from handlers.orders import refresh_product_message

        await refresh_product_message(bot, product_id)
        logger.info("مهلت سفارش محصول #%s تمام شد و پیام گروه به‌روز شد", product_id)
    except Exception:
        logger.exception("به‌روزرسانی پیام انقضای محصول #%s شکست خورد", product_id)
    finally:
        _expire_tasks.pop(product_id, None)


def schedule_product_expire(bot: Bot, product_id: int, expires_at: datetime) -> None:
    existing = _expire_tasks.get(product_id)
    if existing and not existing.done():
        existing.cancel()
    _expire_tasks[product_id] = asyncio.create_task(_wait_and_expire(bot, product_id, expires_at))


async def requeue_pending(bot: Bot) -> None:
    """موقع بالا اومدن ربات صدا زده میشه تا آیتم‌های زمان‌بندی‌شده‌ی پست‌نشده دوباره در صف قرار بگیرن."""
    products = await product_service.get_unposted_scheduled_products()
    for product in products:
        scheduled_at = product.scheduled_at
        if scheduled_at.tzinfo is None:
            scheduled_at = scheduled_at.replace(tzinfo=IRAN_TZ)
        schedule_product_post(bot, product.id, scheduled_at)
        logger.info("محصول #%s دوباره زمان‌بندی شد برای %s", product.id, scheduled_at)

    # همه‌ی محصولاتی که مهلت آینده دارن رو برای حذف دکمه زمان‌بندی کن
    for product in await product_service.get_all_products():
        if not product.expires_at:
            continue
        expires_at = product.expires_at
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=IRAN_TZ)
        if expires_at > now_local():
            schedule_product_expire(bot, product.id, expires_at)
            logger.info("انقضای محصول #%s دوباره زمان‌بندی شد برای %s", product.id, expires_at)
        elif product.posted:
            from handlers.orders import refresh_product_message

            await refresh_product_message(bot, product.id)