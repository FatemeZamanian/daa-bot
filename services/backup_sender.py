"""
ارسالِ خودکارِ آخرین بکاپِ دیتابیس به تلگرام (اختیاری).

بکاپ‌هایی که روی همین سرور نگه داشته میشن اگه سرور خراب بشه یا عوض بشه از بین میرن؛
با این قابلیت، هر بکاپ جدید به‌صورت فایل برای BACKUP_CHAT_ID (مثلاً پیوی ادمین یا یه
کانال خصوصی) ارسال میشه و یه نسخه‌ی بیرونی از دیتا همیشه تو تلگرام هست.
فقط وقتی فعاله که BACKUP_CHAT_ID تو .env تنظیم شده باشه.
"""

import asyncio
import logging
from pathlib import Path

from aiogram.types import FSInputFile

from config import BACKUP_CHAT_ID, BACKUP_DIR

logger = logging.getLogger(__name__)

CHECK_INTERVAL_SECONDS = 600
# محدودیتِ ارسال فایل توسط ربات‌ها ۵۰ مگابایته
MAX_FILE_BYTES = 49 * 1024 * 1024


def _marker(path: Path) -> Path:
    return path.with_name(path.name + ".sent")


async def send_new_backup(bot, backup_dir: str | Path = BACKUP_DIR, chat_id: int = BACKUP_CHAT_ID) -> bool:
    """جدیدترین بکاپِ ارسال‌نشده رو می‌فرسته. اگه چیزی ارسال شد True برمی‌گردونه."""
    files = sorted(Path(backup_dir).glob("shopdb_*.sql.gz"))
    if not files:
        return False
    newest = files[-1]
    if _marker(newest).exists():
        return False

    size = newest.stat().st_size
    if size > MAX_FILE_BYTES:
        await bot.send_message(
            chat_id,
            f"⚠️ بکاپ {newest.name} ({size / 1024 / 1024:.0f}MB) برای ارسال تو تلگرام زیادی بزرگه؛ "
            "فقط روی سرور (پوشه‌ی backups) ذخیره شده.",
        )
    else:
        await bot.send_document(
            chat_id,
            FSInputFile(newest),
            caption=f"💾 بکاپ دیتابیس\n{newest.name}",
        )
    _marker(newest).touch()
    return True


async def run_backup_sender(bot) -> None:
    if not BACKUP_CHAT_ID:
        return
    while True:
        try:
            await send_new_backup(bot)
        except Exception:
            logger.exception("ارسال بکاپ به تلگرام ناموفق بود؛ دوباره تلاش میشه")
        await asyncio.sleep(CHECK_INTERVAL_SECONDS)
