from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton

# واحدهای ارزی قابل انتخاب برای قیمت‌گذاری محصول
CURRENCIES = ["لیر", "درهم", "پوند", "یورو", "دلار"]


def currency_select_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=currency, callback_data=f"currency:{currency}")]
            for currency in CURRENCIES
        ]
    )


def images_done_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="✅ پایان ارسال عکس‌ها", callback_data="images_done")]]
    )


def yes_no_keyboard(prefix: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="✅ بله", callback_data=f"{prefix}:yes"),
                InlineKeyboardButton(text="❌ خیر", callback_data=f"{prefix}:no"),
            ]
        ]
    )


def confirm_product_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text="✅ تایید و ارسال به گروه", callback_data="product_confirm")],
            [InlineKeyboardButton(text="❌ لغو", callback_data="product_cancel")],
        ]
    )


def edit_products_keyboard(products, *, callback_prefix: str = "edit_product") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"{p.title} — {p.price:,.0f} {p.currency}",
                    callback_data=f"{callback_prefix}:{p.id}",
                )
            ]
            for p in products
        ]
    )


def active_product_panel_keyboard(product_id: int, *, order_disabled: bool) -> InlineKeyboardMarkup:
    """پنل مدیریت سریع یک محصول فعال: غیرفعال/فعال‌کردن سفارش، تغییر انقضا، تغییر ظرفیت."""
    toggle_text = "✅ فعال کردن سفارش" if order_disabled else "⛔ غیرفعال کردن سفارش"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=toggle_text, callback_data=f"active_toggle:{product_id}")],
            [InlineKeyboardButton(text="⏰ تغییر مهلت سفارش", callback_data=f"active_expires:{product_id}")],
            [InlineKeyboardButton(text="👥 تغییر تعداد مجاز", callback_data=f"active_capacity:{product_id}")],
            [InlineKeyboardButton(text="🔙 بازگشت به لیست", callback_data="active_back_list")],
        ]
    )


def edit_fields_keyboard(product_id: int, *, posted: bool) -> InlineKeyboardMarkup:
    rows = [
        [
            InlineKeyboardButton(text="📝 عنوان", callback_data=f"edit_field:{product_id}:title"),
            InlineKeyboardButton(text="📄 توضیحات", callback_data=f"edit_field:{product_id}:description"),
        ],
        [
            InlineKeyboardButton(text="💰 قیمت", callback_data=f"edit_field:{product_id}:price"),
            InlineKeyboardButton(text="💱 واحد ارز", callback_data=f"edit_field:{product_id}:currency"),
        ],
        [
            InlineKeyboardButton(text="👥 ظرفیت", callback_data=f"edit_field:{product_id}:max_orders"),
            InlineKeyboardButton(text="💳 کارت", callback_data=f"edit_field:{product_id}:card"),
        ],
        [
            InlineKeyboardButton(text="🎨 رنگ‌ها", callback_data=f"edit_field:{product_id}:colors"),
            InlineKeyboardButton(text="📏 سایزها", callback_data=f"edit_field:{product_id}:sizes"),
        ],
        [
            InlineKeyboardButton(text="⏰ مهلت سفارش", callback_data=f"edit_field:{product_id}:expires_at"),
        ],
    ]
    if not posted:
        rows.append(
            [
                InlineKeyboardButton(
                    text="📌 زمان پست",
                    callback_data=f"edit_field:{product_id}:scheduled_at",
                )
            ]
        )
    rows.append([InlineKeyboardButton(text="✅ تمام", callback_data="edit_done")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def edit_currency_keyboard(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=currency,
                    callback_data=f"edit_currency:{product_id}:{currency}",
                )
            ]
            for currency in CURRENCIES
        ]
    )