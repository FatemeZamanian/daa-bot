from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def card_toggle_keyboard(card_id: int, *, is_active: bool) -> InlineKeyboardMarkup:
    text = "🔴 غیرفعال کردن" if is_active else "🟢 فعال کردن"
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text=text, callback_data=f"card_toggle:{card_id}")]]
    )


def receipt_verify_keyboard(order_ids: list[int]) -> InlineKeyboardMarkup:
    ids_str = ",".join(str(i) for i in order_ids)
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ تایید", callback_data=f"receipt_ok:{ids_str}"),
                InlineKeyboardButton(text="❌ رد", callback_data=f"receipt_no:{ids_str}"),
            ]
        ]
    )


def receipt_reissue_keyboard(order_ids: list[int]) -> InlineKeyboardMarkup:
    """بعد از رد شدنِ رسید: دکمه‌ی صدورِ مجددِ همون فاکتور (بدون جریمه)."""
    ids_str = ",".join(str(i) for i in order_ids)
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🔁 صدور مجدد", callback_data=f"receipt_re:{ids_str}")]]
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
