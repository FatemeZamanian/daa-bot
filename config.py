import os
from dotenv import load_dotenv

load_dotenv()

# توکن ربات که از BotFather می‌گیرید
BOT_TOKEN = os.getenv("BOT_TOKEN", "")

# آیدی عددی گروهی که پست‌های آیتم توش گذاشته میشه (منفی و با - شروع میشه، مثل -1001234567890)
# اگه صفر بمونه، ربات روی همه‌ی گروه‌هایی که توشونه کار می‌کنه (توصیه نمیشه)
GROUP_CHAT_ID = int(os.getenv("GROUP_CHAT_ID", "0"))

# آیدی عددی ادمین‌هایی که مجازن پست آیتم بذارن (با کاما جدا کنید)
# مثال در .env: ADMIN_IDS=111111111,222222222
ADMIN_IDS = [int(x) for x in os.getenv("ADMIN_IDS", "").split(",") if x.strip()]

# آیدی عددی ادمین حسابداری که گزارش مشتری‌های جدید رو دریافت می‌کنه (اختیاری)
ACCOUNTING_ADMIN_ID = int(os.getenv("ACCOUNTING_ADMIN_ID", "0"))

# کلمه/کلمات کلیدی که کاربر باید ریپلای بزنه تا سفارش ثبت بشه (با کاما جدا کنید)
ORDER_KEYWORDS = [k.strip() for k in os.getenv("ORDER_KEYWORDS", "من").split(",") if k.strip()]