from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def order_start_keyboard(product_id: int) -> InlineKeyboardMarkup:
    """دکمه اصلی «ثبت سفارش» که زیر پست محصول در گروه قرار می‌گیرد."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🛒 ثبت سفارش",
                    callback_data=f"order:start:{product_id}",
                )
            ]
        ]
    )


def start_bot_prompt_keyboard(bot_username: str) -> InlineKeyboardMarkup:
    """دکمه‌ی دیپ‌لینک برای شروع ربات در پیوی، وقتی نتونستیم مستقیم پیام بدیم."""
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🚀 شروع ربات در پیوی",
                    url=f"https://t.me/{bot_username}?start=profile",
                )
            ]
        ]
    )


def color_select_keyboard(product_id: int, user_id: int, colors: list[str]) -> InlineKeyboardMarkup:
    """کیبورد انتخاب رنگ - داخل خودِ گروه (به‌عنوان ریپلای روی پست محصول) نشون داده میشه."""
    rows = [
        [InlineKeyboardButton(text=color, callback_data=f"order:color:{product_id}:{user_id}:{idx}")]
        for idx, color in enumerate(colors)
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)


def size_select_keyboard(product_id: int, user_id: int, color_idx, sizes: list[str]) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(
                text=size, callback_data=f"order:size:{product_id}:{user_id}:{color_idx}:{idx}"
            )
        ]
        for idx, size in enumerate(sizes)
    ]
    return InlineKeyboardMarkup(inline_keyboard=rows)
