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


def product_options_keyboard(
    product_id: int,
    colors: list[str] | None = None,
    sizes: list[str] | None = None,
) -> InlineKeyboardMarkup:
    """
    کیبورد انتخاب رنگ و سایز - مستقیماً زیر پست محصول در گروه.
    ساختار:
      - اگه رنگ داشته باشیم: هر رنگ یه دکمه با callback order:color:...
      - اگه سایز داشته باشیم: هر سایز یه دکمه با callback order:size:...
      - اگه هر دو داشته باشیم: ابتدا رنگ‌ها (هر کدوم callback order:color:... داره)
        بعد از انتخاب رنگ، پست ادیت میشه و سایزها نشون داده میشن
    """
    keyboard = []

    if colors:
        # هر رنگ یه دکمه جدا
        for idx, color in enumerate(colors):
            keyboard.append([
                InlineKeyboardButton(
                    text=f"🎨 {color}",
                    callback_data=f"order:color:{product_id}:{idx}",
                )
            ])

    if sizes and not colors:
        # فقط سایز داریم (بدون رنگ)
        for idx, size in enumerate(sizes):
            keyboard.append([
                InlineKeyboardButton(
                    text=f"📏 {size}",
                    callback_data=f"order:size:{product_id}:-:{idx}",
                )
            ])

    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def size_after_color_keyboard(product_id: int, color_idx: int, sizes: list[str]) -> InlineKeyboardMarkup:
    """کیبورد سایزها بعد از انتخاب رنگ."""
    keyboard = []
    for idx, size in enumerate(sizes):
        keyboard.append([
            InlineKeyboardButton(
                text=f"📏 {size}",
                callback_data=f"order:size:{product_id}:{color_idx}:{idx}",
            )
        ])
    return InlineKeyboardMarkup(inline_keyboard=keyboard)


def order_success_keyboard(product_id: int) -> InlineKeyboardMarkup:
    """دکمه‌ی ثبت سفارش مجدد (اگه کاربر بخواد دوباره سفارش بده)."""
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