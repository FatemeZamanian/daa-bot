from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def card_toggle_keyboard(card_id: int, *, is_active: bool) -> InlineKeyboardMarkup:
    text = "🔴 غیرفعال کردن" if is_active else "🟢 فعال کردن"
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=f"card_toggle:{card_id}")]]
    )


def receipt_verify_keyboard(user_id: int, invoice_message_id: int) -> InlineKeyboardMarkup:
    """
    دکمه‌های تایید/ردِ رسید. callback_data بر اساس «شناسه‌ی فاکتور» (کاربر + پیام فاکتور) ساخته میشه،
    نه لیستِ آیدیِ سفارش‌ها: تلگرام callback_data رو به ۶۴ بایت محدود می‌کنه و یک فاکتورِ ۱۰ تا ۱۲
    آیتمی با لیستِ آیدی‌ها از این سقف رد میشد و ارسالِ رسید برای مشتری خطا می‌داد.
    (هندلرها فرمتِ قدیمیِ «receipt_ok:1,2,3» رو هم برای دکمه‌های قبلاً ارسال‌شده می‌فهمن.)
    """
    ref = f"{user_id}:{invoice_message_id}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ تایید", callback_data=f"receipt_ok:{ref}"),
                InlineKeyboardButton(text="❌ رد", callback_data=f"receipt_no:{ref}"),
            ]
        ]
    )


def receipt_reissue_keyboard(user_id: int, invoice_message_id: int) -> InlineKeyboardMarkup:
    """بعد از رد شدنِ رسید: دکمه‌ی صدورِ مجددِ همون فاکتور (بدون جریمه)."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="🔁 صدور مجدد", callback_data=f"receipt_re:{user_id}:{invoice_message_id}")]
        ]
    )


def card_select_keyboard(cards, *, callback_prefix: str) -> InlineKeyboardMarkup:
    """برای انتخاب کارت موقع ساخت/ویرایش محصول."""
    rows = [
        [
            InlineKeyboardButton(
                text=f"💳 {c.title} ({c.card_number})",
                callback_data=f"{callback_prefix}:{c.id}",
            )
        ]
        for c in cards
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)
