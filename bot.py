import logging
import re
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from zoneinfo import ZoneInfo

IRAN_TZ = ZoneInfo("Asia/Tehran")


from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.constants import ChatType, ReactionEmoji
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)

import config
import db

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s", level=logging.INFO
)
logger = logging.getLogger(__name__)

STATUS_LABELS = {
    "pending": "⏳ در انتظار",
    "done": "✅ انجام شد",
    "cancelled": "❌ لغو شد",
}

# state موقتِ درون‌حافظه‌ای برای مکالمه‌ی گرفتن نام/آدرس/تلفن خریدار
# ساختار: {user_id: {"step": "full_name" | "address" | "phone", "data": {...}}}
pending_profile_state: dict[int, dict] = {}

# state موقتِ درون‌حافظه‌ای برای ساخت آیتم جدید توسط ادمین (مکالمه‌ی /newitem)
_new_item_draft: dict[int, dict] = {}

NEWITEM_CONTENT, NEWITEM_KEYWORD, NEWITEM_TIME, NEWITEM_CONFIRM = range(4)


def _is_authorized(user_id: int) -> bool:
    return user_id in config.ADMIN_IDS or user_id == config.ACCOUNTING_ADMIN_ID


# ---------------------------------------------------------------------------
# شروع
# ---------------------------------------------------------------------------

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    await update.message.reply_text(
        f"سلام {user.first_name} 👋\n"
        "ربات فروشگاه فعاله. وقتی خریدی رو در گروه ثبت کنید، "
        "اگه خرید اولتون باشه از همینجا اطلاعات لازم رو ازتون می‌پرسم."
    )


# ---------------------------------------------------------------------------
# ثبت سفارش با ریپلای در گروه
# ---------------------------------------------------------------------------

async def handle_group_reply(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None or message.reply_to_message is None:
        return
    if message.chat.type not in (ChatType.GROUP, ChatType.SUPERGROUP):
        return
    if config.GROUP_CHAT_ID and message.chat_id != config.GROUP_CHAT_ID:
        return

    original = message.reply_to_message

    # اگه پیامِ ریپلای‌شده یکی از آیتم‌هایی باشه که خودِ ربات زمان‌بندی و پست کرده،
    # کلمه‌ی کلیدیِ مخصوص همون آیتم استفاده میشه؛ وگرنه (پست دستی ادمین) از کلمات پیش‌فرض استفاده میشه.
    scheduled_item = db.get_scheduled_item_by_message(message.chat_id, original.message_id)

    if scheduled_item:
        keyword_list = [scheduled_item["keyword"]] if scheduled_item["keyword"] else config.ORDER_KEYWORDS
    else:
        original_sender = original.from_user
        if original_sender is None or original_sender.id not in config.ADMIN_IDS:
            return  # فقط ریپلای روی پستِ آیتمِ ادمین یا آیتمِ زمان‌بندی‌شده حساب میشه
        keyword_list = config.ORDER_KEYWORDS

    text = (message.text or "").strip()
    if text not in keyword_list:
        return

    buyer = message.from_user
    if buyer is None or buyer.is_bot:
        return

    item_message_id = original.message_id
    item_text = original.text or original.caption or "(بدون متن - احتمالا عکس/فایل)"

    if db.order_exists(buyer.id, item_message_id):
        return  # قبلا برای همین آیتم ثبت شده، تکراری نادیده گرفته میشه

    order_id = db.add_order(
        user_id=buyer.id,
        username=buyer.username or buyer.full_name,
        chat_id=message.chat_id,
        item_message_id=item_message_id,
        item_text=item_text,
    )
    logger.info("سفارش جدید ثبت شد: id=%s user=%s item_msg=%s", order_id, buyer.id, item_message_id)

    try:
        await message.set_reaction(ReactionEmoji.THUMBS_UP)
    except Exception as e:
        logger.debug("نتونستم ری‌اکشن بذارم: %s", e)

    await notify_admins_new_order(context, order_id, buyer, item_text)

    if scheduled_item:
        await refresh_item_buyer_list(
            context,
            chat_id=message.chat_id,
            message_id=original.message_id,
            original_text=scheduled_item["text"],
            content_type=scheduled_item["content_type"],
        )

    customer = db.get_customer(buyer.id)
    if customer is None:
        db.upsert_customer_basic(buyer.id, buyer.username or "", buyer.full_name)
        customer = db.get_customer(buyer.id)

    if not customer["profile_completed"]:
        await request_customer_info(context, buyer)


async def refresh_item_buyer_list(
    context: ContextTypes.DEFAULT_TYPE, chat_id: int, message_id: int, original_text: str, content_type: str
):
    """پیامِ خودِ ربات رو ادیت می‌کنه و لیست خریدارهای فعلیِ اون آیتم رو زیرش می‌ذاره."""
    orders = db.get_orders_for_item(message_id)
    if orders:
        lines = [
            f"{i}. [{o['username']}](tg://user?id={o['user_id']})"
            for i, o in enumerate(orders, start=1)
        ]
        buyers_block = "\n".join(lines)
    else:
        buyers_block = "هنوز کسی ثبت نکرده"

    base_text = original_text or ""
    new_text = f"{base_text}\n\n🧾 خریداران ({len(orders)} نفر):\n{buyers_block}"

    # محدودیت طول کپشن/متن تلگرام؛ اگه لیست خیلی طولانی شد فقط تعداد رو نشون میده
    if len(new_text) > 3900:
        new_text = f"{base_text}\n\n🧾 تعداد خریداران: {len(orders)} نفر\n(لیست کامل با دستور /orders all)"

    try:
        if content_type == "photo":
            await context.bot.edit_message_caption(
                chat_id=chat_id, message_id=message_id, caption=new_text, parse_mode="Markdown"
            )
        else:
            await context.bot.edit_message_text(
                chat_id=chat_id, message_id=message_id, text=new_text, parse_mode="Markdown"
            )
    except Exception as e:
        logger.warning("نتونستم پیام آیتم رو با لیست خریداران آپدیت کنم: %s", e)


# ---------------------------------------------------------------------------
# مدیریت وضعیت سفارش (دکمه‌های شیشه‌ای)
# ---------------------------------------------------------------------------

def _order_keyboard(order_id: int, status: str) -> InlineKeyboardMarkup:
    if status == "pending":
        buttons = [
            InlineKeyboardButton("✅ انجام شد", callback_data=f"order:{order_id}:done"),
            InlineKeyboardButton("❌ لغو", callback_data=f"order:{order_id}:cancelled"),
        ]
    else:
        buttons = [
            InlineKeyboardButton("↩️ برگردون به در انتظار", callback_data=f"order:{order_id}:pending"),
        ]
    return InlineKeyboardMarkup([buttons])


def _order_admin_text(order_id: int, buyer_mention: str, item_text: str, status: str) -> str:
    return (
        f"🛒 سفارش #{order_id}\n"
        f"خریدار: {buyer_mention}\n"
        f"آیتم: {item_text[:120]}\n"
        f"وضعیت: {STATUS_LABELS.get(status, status)}"
    )


async def notify_admins_new_order(context: ContextTypes.DEFAULT_TYPE, order_id: int, buyer, item_text: str):
    buyer_mention = f"[{buyer.full_name}](tg://user?id={buyer.id})"
    text = _order_admin_text(order_id, buyer_mention, item_text, "pending")
    keyboard = _order_keyboard(order_id, "pending")

    recipients = set(config.ADMIN_IDS)
    if config.ACCOUNTING_ADMIN_ID:
        recipients.add(config.ACCOUNTING_ADMIN_ID)

    for admin_id in recipients:
        try:
            await context.bot.send_message(
                chat_id=admin_id, text=text, parse_mode="Markdown", reply_markup=keyboard
            )
        except Exception as e:
            logger.warning("نتونستم اعلان سفارش رو به ادمین %s بفرستم: %s", admin_id, e)


async def handle_order_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user

    if not _is_authorized(user.id):
        await query.answer("شما اجازه‌ی مدیریت سفارش‌ها رو ندارید.", show_alert=True)
        return

    try:
        _, order_id_str, new_status = query.data.split(":")
        order_id = int(order_id_str)
    except (ValueError, AttributeError):
        await query.answer("داده‌ی نامعتبر.", show_alert=True)
        return

    order = db.get_order(order_id)
    if order is None:
        await query.answer("این سفارش پیدا نشد.", show_alert=True)
        return

    handled_by = f"@{user.username}" if user.username else user.full_name
    db.update_order_status(order_id, new_status, handled_by)

    buyer_mention = f"[{order['username']}](tg://user?id={order['user_id']})"
    new_text = _order_admin_text(order_id, buyer_mention, order["item_text"], new_status)
    new_text += f"\nتوسط: {handled_by}"

    await query.edit_message_text(
        text=new_text, parse_mode="Markdown", reply_markup=_order_keyboard(order_id, new_status)
    )
    await query.answer("ثبت شد ✅")


async def cmd_orders(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """
    استفاده:
      /orders            -> سفارش‌های «در انتظار» رو با دکمه مدیریت نشون میده
      /orders done       -> سفارش‌های انجام‌شده رو لیست می‌کنه (بدون دکمه)
      /orders cancelled  -> سفارش‌های لغوشده رو لیست می‌کنه
      /orders all        -> همه‌ی سفارش‌ها رو به‌صورت متنی خلاصه می‌کنه
    """
    if not _is_authorized(update.effective_user.id):
        return

    arg = context.args[0].lower() if context.args else "pending"

    if arg == "all":
        orders = db.get_all_orders()
        if not orders:
            await update.message.reply_text("هنوز سفارشی ثبت نشده.")
            return
        lines = [
            f"#{o['id']} | {STATUS_LABELS.get(o['status'], o['status'])} | @{o['username']} | "
            f"{o['item_text'][:35]} | {o['created_at'][:16]}"
            for o in orders[:50]
        ]
        text = "خلاصه‌ی همه‌ی سفارش‌ها:\n" + "\n".join(lines)
        if len(orders) > 50:
            text += f"\n\n(و {len(orders) - 50} سفارش دیگر...)"
        await update.message.reply_text(text)
        return

    status = arg if arg in STATUS_LABELS else "pending"
    orders = db.get_orders_by_status(status=status, limit=20)

    if not orders:
        await update.message.reply_text(f"سفارشی با وضعیت «{STATUS_LABELS.get(status, status)}» نیست.")
        return

    await update.message.reply_text(
        f"سفارش‌های با وضعیت «{STATUS_LABELS.get(status, status)}» ({len(orders)} مورد):"
    )
    for o in orders:
        buyer_mention = f"[{o['username']}](tg://user?id={o['user_id']})"
        text = _order_admin_text(o["id"], buyer_mention, o["item_text"], o["status"])
        await update.message.reply_text(
            text, parse_mode="Markdown", reply_markup=_order_keyboard(o["id"], o["status"])
        )


# ---------------------------------------------------------------------------
# گرفتن نام/آدرس/تلفن از خریدارهای اولی (در پیوی)
# ---------------------------------------------------------------------------

async def request_customer_info(context: ContextTypes.DEFAULT_TYPE, buyer):
    pending_profile_state[buyer.id] = {"step": "full_name", "data": {}}
    try:
        await context.bot.send_message(
            chat_id=buyer.id,
            text=(
                "سلام 🌸 ممنون بابت خرید!\n"
                "چون این خرید اولتونه، برای تکمیل سفارش چند تا اطلاعات لازم داریم.\n\n"
                "لطفاً *نام و نام‌خانوادگی* رو بفرستید:"
            ),
            parse_mode="Markdown",
        )
    except Exception as e:
        logger.warning("نتونستم به کاربر %s پیام خصوصی بدم: %s", buyer.id, e)
        if config.GROUP_CHAT_ID and context.bot.username:
            deep_link = f"https://t.me/{context.bot.username}?start=order"
            try:
                await context.bot.send_message(
                    chat_id=config.GROUP_CHAT_ID,
                    text=(
                        f"[{buyer.full_name}](tg://user?id={buyer.id}) عزیز، برای ثبت اطلاعات خرید "
                        f"لطفاً اول ربات رو استارت کنید: {deep_link}"
                    ),
                    parse_mode="Markdown",
                )
            except Exception as e2:
                logger.error("نتونستم پیام راهنما رو توی گروه هم بفرستم: %s", e2)


async def handle_private_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    message = update.effective_message
    if message is None or message.chat.type != ChatType.PRIVATE:
        return

    user = update.effective_user
    state = pending_profile_state.get(user.id)
    if not state:
        return  # هیچ مکالمه‌ی در انتظاری برای این کاربر نیست

    text = (message.text or "").strip()
    if not text:
        await message.reply_text("لطفاً به صورت متنی ارسال کنید.")
        return

    if state["step"] == "full_name":
        state["data"]["full_name"] = text
        state["step"] = "address"
        await message.reply_text("عالی 🙌 حالا *آدرس کامل* رو بفرستید:", parse_mode="Markdown")

    elif state["step"] == "address":
        state["data"]["address"] = text
        state["step"] = "phone"
        await message.reply_text("و در آخر، *شماره تماس* رو بفرستید:", parse_mode="Markdown")

    elif state["step"] == "phone":
        state["data"]["phone"] = text
        db.complete_customer_profile(
            user_id=user.id,
            full_name=state["data"]["full_name"],
            phone=state["data"]["phone"],
            address=state["data"]["address"],
        )
        del pending_profile_state[user.id]
        await message.reply_text("ممنون! اطلاعاتتون با موفقیت ثبت شد ✅\nسفارشتون به زودی پردازش میشه.")

        if config.ACCOUNTING_ADMIN_ID:
            try:
                await context.bot.send_message(
                    chat_id=config.ACCOUNTING_ADMIN_ID,
                    text=(
                        "🧾 اطلاعات یک مشتری جدید ثبت شد:\n"
                        f"نام: {state['data']['full_name']}\n"
                        f"آدرس: {state['data']['address']}\n"
                        f"تلفن: {state['data']['phone']}\n"
                        f"یوزرنیم: @{user.username or '-'}\n"
                        f"آیدی عددی: {user.id}"
                    ),
                )
            except Exception as e:
                logger.error("نتونستم گزارش به ادمین حسابداری بفرستم: %s", e)


async def cmd_pending(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update.effective_user.id):
        return
    pending = db.get_pending_customers()
    if not pending:
        await update.message.reply_text("مشتری‌ای در انتظار تکمیل اطلاعات نیست.")
        return
    lines = [f"@{c['username'] or '-'}  (آیدی: {c['user_id']})" for c in pending]
    await update.message.reply_text("در انتظار تکمیل اطلاعات:\n" + "\n".join(lines))


# ---------------------------------------------------------------------------
# ساخت و زمان‌بندی آیتم توسط ادمین (/newitem)
# ---------------------------------------------------------------------------

def parse_scheduled_time(text: str) -> datetime | None:
    """
    فرمت‌های پشتیبانی‌شده:
      - «امروز 18:30»
      - «فردا 09:00»
      - «2026-07-30 18:30» (تاریخ میلادی: YYYY-MM-DD HH:MM)
    زمان بر اساس ساعت سیستمِ سروری که ربات روش اجرا میشه محاسبه میشه.
    """
    text = text.strip()
    now = datetime.now(IRAN_TZ)

    m = re.match(r"^(امروز|فردا)\s+(\d{1,2}):(\d{2})$", text)
    if m:
        day_word, hh, mm = m.groups()
        hh, mm = int(hh), int(mm)
        if not (0 <= hh <= 23 and 0 <= mm <= 59):
            return None
        target_date = now.date() if day_word == "امروز" else (now + timedelta(days=1)).date()
        return datetime.combine(
    target_date,
    datetime.min.time(),
    tzinfo=IRAN_TZ
).replace(
    hour=hh,
    minute=mm
)
    m2 = re.match(r"^(\d{4})-(\d{2})-(\d{2})\s+(\d{1,2}):(\d{2})$", text)
    if m2:
        y, mo, d, hh, mm = map(int, m2.groups())
        try:
            return datetime(y, mo, d, hh, mm, tzinfo=IRAN_TZ)
        except ValueError:
            return None

    return None


async def newitem_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    if update.effective_chat.type != ChatType.PRIVATE:
        await update.message.reply_text("لطفاً این دستور رو توی پیوی ربات بزنید.")
        return ConversationHandler.END
    if user.id not in config.ADMIN_IDS:
        await update.message.reply_text("این قابلیت فقط برای ادمین‌هاست.")
        return ConversationHandler.END

    _new_item_draft[user.id] = {}
    await update.message.reply_text(
        "بسیار خب، بریم یک آیتم جدید بسازیم 🛍️\n\n"
        "متن آیتم رو بفرستید (می‌تونید عکس همراه با کپشن هم بفرستید).\n"
        "برای لغو در هر مرحله /cancel رو بزنید."
    )
    return NEWITEM_CONTENT


async def newitem_receive_content(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    message = update.message
    draft = _new_item_draft.setdefault(user.id, {})

    if message.photo:
        draft["content_type"] = "photo"
        draft["photo_file_id"] = message.photo[-1].file_id
        draft["text"] = message.caption or ""
    else:
        draft["content_type"] = "text"
        draft["text"] = message.text or ""
        draft["photo_file_id"] = None

    if draft["content_type"] == "text" and not draft["text"]:
        await message.reply_text("متن خالیه، دوباره بفرستید یا عکس با کپشن ارسال کنید.")
        return NEWITEM_CONTENT

    await message.reply_text(
        "کلمه‌ی کلیدیِ مخصوص این آیتم رو بفرستید (مثلاً «من»).\n"
        f"یا بنویسید «پیش‌فرض» تا از کلمات پیش‌فرض ({', '.join(config.ORDER_KEYWORDS)}) استفاده بشه."
    )
    return NEWITEM_KEYWORD


async def newitem_receive_keyword(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (update.message.text or "").strip()
    draft = _new_item_draft[user.id]
    draft["keyword"] = None if text in ("پیش‌فرض", "پیشفرض", "") else text

    await update.message.reply_text(
        "چه زمانی این آیتم توی گروه گذاشته بشه؟ یکی از این فرمت‌ها رو بفرستید:\n"
        "• «امروز 18:30»\n"
        "• «فردا 09:00»\n"
        "• «2026-07-30 18:30» (تاریخ میلادی: سال-ماه-روز ساعت:دقیقه)"
    )
    return NEWITEM_TIME


async def newitem_receive_time(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user = update.effective_user
    text = (update.message.text or "").strip()
    target = parse_scheduled_time(text)

    if target is None:
        await update.message.reply_text(
            "فرمت زمان قابل تشخیص نبود 🤔 یکی از این‌ها رو امتحان کنید:\n"
            "«امروز 18:30» یا «فردا 09:00» یا «2026-07-30 18:30»"
        )
        return NEWITEM_TIME

    if target < datetime.now(IRAN_TZ) - timedelta(minutes=1):
        await update.message.reply_text("این زمان گذشته. یه زمان در آینده بفرستید.")
        return NEWITEM_TIME

    draft = _new_item_draft[user.id]
    draft["scheduled_at"] = target

    preview = draft["text"] or "(بدون متن، فقط عکس)"
    kw = draft["keyword"] or " / ".join(config.ORDER_KEYWORDS)
    await update.message.reply_text(
        f"پیش‌نمایش:\n\n{preview}\n\n"
        f"کلمه‌ی کلیدی: {kw}\n"
        f"زمان انتشار: {target.strftime('%Y-%m-%d %H:%M')}\n\n"
        "تایید می‌کنید؟",
        reply_markup=InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ تایید و زمان‌بندی", callback_data="newitem:confirm"),
                    InlineKeyboardButton("❌ لغو", callback_data="newitem:cancel"),
                ]
            ]
        ),
    )
    return NEWITEM_CONFIRM


async def newitem_confirm(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    user = update.effective_user
    await query.answer()

    if query.data == "newitem:cancel":
        _new_item_draft.pop(user.id, None)
        await query.edit_message_text("ساخت آیتم لغو شد.")
        return ConversationHandler.END

    draft = _new_item_draft.pop(user.id, None)
    if not draft:
        await query.edit_message_text("اطلاعاتی پیدا نشد، لطفاً دوباره با /newitem شروع کنید.")
        return ConversationHandler.END

    item_id = db.add_scheduled_item(
        admin_id=user.id,
        content_type=draft["content_type"],
        text=draft["text"],
        photo_file_id=draft.get("photo_file_id"),
        keyword=draft.get("keyword"),
        scheduled_at_iso=draft["scheduled_at"].isoformat(),
    )
    schedule_item_job(context.application, item_id, draft["scheduled_at"])

    await query.edit_message_text(
        f"زمان‌بندی شد ✅ (آیتم #{item_id})\n"
        f"سر ساعت {draft['scheduled_at'].strftime('%Y-%m-%d %H:%M')} خودکار توی گروه گذاشته میشه."
    )
    return ConversationHandler.END


async def newitem_cancel_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    _new_item_draft.pop(update.effective_user.id, None)
    await update.message.reply_text("لغو شد.")
    return ConversationHandler.END


def schedule_item_job(application, item_id: int, scheduled_at: datetime):
    delay = (scheduled_at - datetime.now(IRAN_TZ)).total_seconds()
    if delay < 0:
        delay = 2  # اگه به هر دلیلی زمان گذشته، تقریبا بلافاصله پست میشه
    application.job_queue.run_once(
        post_scheduled_item_job, when=delay, data={"item_id": item_id}, name=f"item-{item_id}"
    )


async def post_scheduled_item_job(context: ContextTypes.DEFAULT_TYPE):
    item_id = context.job.data["item_id"]
    await post_scheduled_item(context, item_id)


async def post_scheduled_item(context: ContextTypes.DEFAULT_TYPE, item_id: int):
    item = db.get_scheduled_item(item_id)
    if item is None or item["posted"]:
        return
    if not config.GROUP_CHAT_ID:
        logger.error("GROUP_CHAT_ID تنظیم نشده، نمی‌تونم آیتم #%s رو پست کنم", item_id)
        return

    try:
        if item["content_type"] == "photo" and item["photo_file_id"]:
            sent = await context.bot.send_photo(
                chat_id=config.GROUP_CHAT_ID,
                photo=item["photo_file_id"],
                caption=item["text"] or None,
            )
        else:
            sent = await context.bot.send_message(
                chat_id=config.GROUP_CHAT_ID,
                text=item["text"] or "-",
            )
        db.mark_item_posted(item_id, config.GROUP_CHAT_ID, sent.message_id)
        logger.info("آیتم #%s با موفقیت پست شد، message_id=%s", item_id, sent.message_id)
    except Exception as e:
        logger.error("پست کردن آیتم #%s شکست خورد: %s", item_id, e)
        if item["admin_id"]:
            try:
                await context.bot.send_message(
                    chat_id=item["admin_id"], text=f"⚠️ پست‌کردن آیتم زمان‌بندی‌شده‌ی #{item_id} شکست خورد: {e}"
                )
            except Exception:
                pass


async def cmd_myitems(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update.effective_user.id):
        return
    items = db.get_unposted_items()
    if not items:
        await update.message.reply_text("هیچ آیتم زمان‌بندی‌شده‌ای در صف انتظار نیست.")
        return
    lines = [
        f"#{it['id']} | {it['scheduled_at'][:16]} | {(it['text'] or '(عکس بدون کپشن)')[:35]}"
        for it in items
    ]
    await update.message.reply_text(
        "آیتم‌های در صف انتشار:\n" + "\n".join(lines) + "\n\nبرای لغو یکی از اونا: /cancelitem <شماره>"
    )


async def cmd_cancelitem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update.effective_user.id):
        return
    if not context.args:
        await update.message.reply_text("استفاده: /cancelitem <شماره آیتم>\nشماره رو از /myitems بگیرید.")
        return
    try:
        item_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("شماره آیتم نامعتبره.")
        return

    item = db.get_scheduled_item(item_id)
    if not item or item["posted"]:
        await update.message.reply_text("این آیتم پیدا نشد یا قبلاً پست شده (دیگه قابل لغو نیست).")
        return

    db.delete_scheduled_item(item_id)
    for job in context.application.job_queue.get_jobs_by_name(f"item-{item_id}"):
        job.schedule_removal()
    await update.message.reply_text(f"آیتم #{item_id} لغو شد.")


def reschedule_pending_items(application):
    """موقع بالا اومدن ربات، آیتم‌هایی که هنوز پست نشدن رو دوباره زمان‌بندی می‌کنه."""
    for item in db.get_unposted_items():
        try:
            scheduled_at = datetime.fromisoformat(item["scheduled_at"])
        except ValueError:
            continue
        schedule_item_job(application, item["id"], scheduled_at)
        logger.info("آیتم #%s دوباره زمان‌بندی شد برای %s", item["id"], scheduled_at)


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------

def main():
    if not config.BOT_TOKEN:
        raise RuntimeError("BOT_TOKEN تنظیم نشده. فایل .env رو بررسی کنید.")

    db.init_db()
    app = ApplicationBuilder().token(config.BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("orders", cmd_orders))
    app.add_handler(CommandHandler("pending", cmd_pending))
    app.add_handler(CommandHandler("myitems", cmd_myitems))
    app.add_handler(CommandHandler("cancelitem", cmd_cancelitem))
    app.add_handler(CallbackQueryHandler(handle_order_callback, pattern=r"^order:\d+:\w+$"))

    newitem_conv = ConversationHandler(
        entry_points=[CommandHandler("newitem", newitem_start)],
        states={
            NEWITEM_CONTENT: [
                MessageHandler((filters.TEXT | filters.PHOTO) & ~filters.COMMAND, newitem_receive_content)
            ],
            NEWITEM_KEYWORD: [MessageHandler(filters.TEXT & ~filters.COMMAND, newitem_receive_keyword)],
            NEWITEM_TIME: [MessageHandler(filters.TEXT & ~filters.COMMAND, newitem_receive_time)],
            NEWITEM_CONFIRM: [CallbackQueryHandler(newitem_confirm, pattern=r"^newitem:(confirm|cancel)$")],
        },
        fallbacks=[CommandHandler("cancel", newitem_cancel_command)],
    )
    app.add_handler(newitem_conv)

    # ریپلای‌های داخل گروه که حاوی کلمه کلیدی هستن
    app.add_handler(
        MessageHandler(
            filters.ChatType.GROUPS & filters.REPLY & filters.TEXT & ~filters.COMMAND,
            handle_group_reply,
        )
    )
    # پیام‌های خصوصی برای جریان گرفتن نام/آدرس/تلفن (باید بعد از newitem_conv اضافه بشه)
    app.add_handler(
        MessageHandler(
            filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND,
            handle_private_message,
        )
    )

    reschedule_pending_items(app)

    logger.info("ربات در حال اجراست...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()