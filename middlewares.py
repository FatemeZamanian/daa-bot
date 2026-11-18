from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from services import user_service


class EnsureUserRegistered(BaseMiddleware):
    """
    هر کاربری که توی پیوی با ربات تعامل کنه (پیام یا دکمه)، خودکار «شناخته‌شده» ثبت میشه؛
    پس بعد از آپدیت/ری‌استارت (یا حتی خالی‌شدنِ دیتابیس) لازم نیست دوباره /start بزنه.

    دکمه‌های داخل گروه عمداً نادیده گرفته میشن: کسی که فقط تو گروه کلیک کرده ممکنه
    هنوز ربات رو استارت نکرده باشه و نشه بهش پیوی داد.
    """

    def __init__(self) -> None:
        # آخرین (یوزرنیم، نام) ثبت‌شده برای هر کاربر؛ اگه عوض بشه دوباره تو دیتابیس به‌روز میشه
        self._seen: dict[int, tuple] = {}

    async def __call__(self, handler, event, data):
        user = getattr(event, "from_user", None)
        chat = event.chat if isinstance(event, Message) else (
            event.message.chat if isinstance(event, CallbackQuery) and event.message else None
        )
        if user and not user.is_bot and chat is not None and chat.type == "private":
            snapshot = (user.username, user.full_name)
            # قبلاً فقط «اولین تعامل» ثبت می‌شد و تغییرِ یوزرنیم تا ری‌استارتِ بعدی تو دیتابیس نمی‌نشست؛
            # در نتیجه صدورِ فاکتور با یوزرنیمِ جدید «پیدا نشد» می‌داد یا به یوزرنیمِ قدیمی می‌رفت.
            if self._seen.get(user.id) != snapshot:
                try:
                    await user_service.ensure_user(user.id, user.username, user.full_name)
                    self._seen[user.id] = snapshot
                except Exception:
                    # ثبت کاربر نباید جلوی کارِ اصلیِ ربات رو بگیره
                    pass
        return await handler(event, data)
