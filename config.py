import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")

# آیدی عددی ادمین‌ها - در فایل .env با کاما جدا کنید مثل: ADMIN_IDS=111111,222222
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]

# آیدی گروهی که پست محصولات و سفارش‌ها در آن ارسال می‌شود (باید با - شروع شود)
GROUP_ID = int(os.getenv("GROUP_ID", "0"))

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///shop.db")

# آدرس Redis برای نگه‌داریِ وضعیتِ مکالمه‌ها (فرم‌های نیمه‌تمام ادمین/مشتری) بین ری‌استارت‌ها.
# اگه خالی باشه، وضعیت‌ها فقط تو حافظه نگه داشته میشن و با هر ری‌استارت/آپدیت ربات پاک میشن.
REDIS_URL = os.getenv("REDIS_URL", "")

# پوشه‌ی بکاپ‌های دیتابیس (توسط سرویس backup ساخته میشه) و چتی که بکاپ‌ها بهش ارسال میشن (اختیاری؛
# مثلاً آیدی عددی پیویِ ادمین یا یه کانال خصوصی). ۰ یعنی ارسال به تلگرام غیرفعال.
BACKUP_DIR = os.getenv("BACKUP_DIR", "/backups")
BACKUP_CHAT_ID = int(os.getenv("BACKUP_CHAT_ID", "0"))

# آیدی کانالی که بعد از تایید سفارش‌ها توسط ادمین، پست عکس محصول + لیست تاییدشده‌ها توش می‌ره
CONFIRM_CHANNEL_ID = int(os.getenv("CONFIRM_CHANNEL_ID", "0"))

# کانالِ (خصوصیِ) بکاپِ اکسل: هر EXCEL_BACKUP_INTERVAL_HOURS ساعت یک فایل اکسل شامل سفارش‌ها،
# فاکتورها، بدهی‌ها و ... بهش ارسال میشه. ربات باید تو اون کانال ادمین باشه. ۰ یعنی غیرفعال.
EXCEL_BACKUP_CHAT_ID = int(os.getenv("EXCEL_BACKUP_CHAT_ID", "0"))
EXCEL_BACKUP_INTERVAL_HOURS = float(os.getenv("EXCEL_BACKUP_INTERVAL_HOURS", "3"))

# اگه ۱ باشه (پیش‌فرض)، علاوه بر ۳ شیتِ اصلی (سفارش‌های جاری / فاکتورهای پرداخت‌نشده / بدهکاران)
# شیت‌های مرجع (همه‌ی فاکتورها، همه‌ی سفارش‌ها، کاربران، محصولات، تنظیمات) هم تو فایل میاد.
# ۰ یعنی فقط شیت‌های اصلی.
EXCEL_BACKUP_EXTRA_SHEETS = os.getenv("EXCEL_BACKUP_EXTRA_SHEETS", "1").strip().lower() not in ("0", "false", "no", "")
