from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def start_bot_prompt_keyboard(bot_username: str) -> InlineKeyboardMarkup:
    """دکمه‌ی دیپ‌لینک برای شروع ربات در پیوی."""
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


def product_order_keyboard(
    product_id: int,
    colors: list[str] | None = None,
    sizes: list[str] | None = None,
) -> InlineKeyboardMarkup:
    """
    کیبورد سفارش محصول — همه combo ها توی یه دکمه.
    فرمت callback_data: order:combo:{product_id}:{color_idx}:{size_idx}
    """
    keyboard = []

    colors = colors or []
    sizes = sizes or []

    if colors and sizes:
        # هر combo رنگ+سایز یه دکمه
        for ci, color in enumerate(colors):
            row = []
            for si, size in enumerate(sizes):
                row.append(
                    InlineKeyboardButton(
                        text=f"{color} / {size}",
                        callback_data=f"order:combo:{product_id}:{ci}:{si}",
                    )
                )
            keyboard.append(row)

    elif colors:
        # فقط رنگ
        row = []
        for ci, color in enumerate(colors):
            row.append(
                InlineKeyboardButton(
                    text=f"🎨 {color}",
                    callback_data=f"order:combo:{product_id}:{ci}:-",
                )
            )
        keyboard.append(row)

    elif sizes:
        # فقط سایز
        row = []
        for si, size in enumerate(sizes):
            row.append(
                InlineKeyboardButton(
                    text=f"📏 {size}",
                    callback_data=f"order:combo:{product_id}:-:{si}",
                )
            )
        keyboard.append(row)

    else:
        # بدون رنگ و سایز
        keyboard.append([
            InlineKeyboardButton(
                text="🛒 ثبت سفارش",
                callback_data=f"order:combo:{product_id}:-:-",
            )
        ])

    return InlineKeyboardMarkup(inline_keyboard=keyboard)