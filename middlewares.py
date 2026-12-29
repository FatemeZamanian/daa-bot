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


class ProfileFormEscape(BaseMiddleware):
    """
    اگه کاربر وسط فرمِ نام/آدرس/تلفن یکی از دکمه‌های منو یا /start رو بزنه، فرم لغو میشه
    تا متنِ دکمه به‌عنوان نام یا آدرس ذخیره نشه. باید بعد از ساختنِ Dispatcher ثبت بشه.
    """

    def __init__(self, menu_texts: set[str]) -> None:
        self._menu_texts = menu_texts

    async def __call__(self, handler, event, data):
        msg = getattr(event, "message", None)
        text = (msg.text or "") if msg is not None else ""
        if (
            (text in self._menu_texts or text.startswith("/start"))
            and msg.chat.type == "private"
            and (data.get("raw_state") or "").startswith("ProfileForm:")
        ):
            await data["state"].clear()
            data["raw_state"] = None
        return await handler(event, data)


class AdminMenuResetState(BaseMiddleware):
    """
    وقتی ادمین یکی از دکمه‌های منوی اصلی/زیرمنوها رو می‌زنه، هر فلوی نیمه‌کاره‌ی قبلی (FSM) لغو میشه.

    مشکل قبلی: هندلرهای حالتِ «عکس» (ساخت فاکتور، باربری، پک، افزودن محصول) هر پیامی رو می‌گیرن؛
    اگه ادمین وسطِ اون فلوها رها کرده بود، زدنِ «💱 نرخ ارز» (یا هر دکمه‌ی دیگه‌ی منو) جواب
    «لطفاً یک عکس بفرست» می‌گرفت و منو کار نمی‌کرد.

    این middleware باید «بعد از» middlewareِ FSM خودِ aiogram ثبت بشه (بعد از ساختنِ Dispatcher).
    """

    def __init__(self, admin_ids, menu_texts: set[str]) -> None:
        self._admin_ids = set(admin_ids)
        self._menu_texts = menu_texts

    async def __call__(self, handler, event, data):
        msg = getattr(event, "message", None)
        if (
            msg is not None
            and msg.text in self._menu_texts
            and msg.from_user is not None
            and msg.from_user.id in self._admin_ids
            and msg.chat.type == "private"
        ):
            state = data.get("state")
            if state is not None and data.get("raw_state") is not None:
                await state.clear()
                data["raw_state"] = None
        return await handler(event, data)
