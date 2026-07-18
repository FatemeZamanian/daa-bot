import os
from dotenv import load_dotenv

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN")

# آیدی عددی ادمین‌ها - در فایل .env با کاما جدا کنید مثل: ADMIN_IDS=111111,222222
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]

# آیدی گروهی که پست محصولات و سفارش‌ها در آن ارسال می‌شود (باید با - شروع شود)
GROUP_ID = int(os.getenv("GROUP_ID", "0"))

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite+aiosqlite:///shop.db")