from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from config import DATABASE_URL


class Base(DeclarativeBase):
    pass


engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)


async def init_db():
    # ایمپورت مدل‌ها قبل از ساخت جدول‌ها ضروریه تا SQLAlchemy اونا رو بشناسه
    from models import product, order, user, exchange_rate, payment_card, shipping_cost, shipping_request, app_setting  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_products_columns(conn)
        await _ensure_orders_columns(conn)


async def _ensure_products_columns(conn) -> None:
    """
    ستون‌های جدید جدول products در نسخه‌های قدیمی‌تر دیتابیس وجود ندارن.
    چون create_all فقط جدول‌های جدید رو می‌سازه (نه تغییر جدول‌های موجود)،
    این تابع در صورت نبودِ ستون، به‌صورت دستی اضافه‌اش می‌کنه.

    هم از SQLite و هم از PostgreSQL پشتیبانی می‌کنه (روی یه دیتابیس تازه که
    create_all هر سه ستون رو از اول ساخته، این تابع عملاً کاری انجام نمی‌ده؛
    فایده‌اش برای وقتیه که یه دیتابیس قدیمی‌تر رو آپدیت می‌کنید).
    """
    if engine.dialect.name == "postgresql":
        # پستگرس از IF NOT EXISTS پشتیبانی می‌کنه، پس نیازی به چک دستی ستون‌ها نیست
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS currency VARCHAR(20) NOT NULL DEFAULT 'لیر'"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS max_orders INTEGER"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS expires_at TIMESTAMP"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS card_id INTEGER"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS is_misc BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS is_freight BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS order_disabled BOOLEAN NOT NULL DEFAULT FALSE"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN IF NOT EXISTS group_photo_ids TEXT"
        )
        return

    if engine.dialect.name != "sqlite":
        return

    result = await conn.exec_driver_sql("PRAGMA table_info(products)")
    columns = [row[1] for row in result.fetchall()]
    if "currency" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN currency VARCHAR(20) NOT NULL DEFAULT 'لیر'"
        )
    if "max_orders" not in columns:
        await conn.exec_driver_sql("ALTER TABLE products ADD COLUMN max_orders INTEGER")
    if "expires_at" not in columns:
        await conn.exec_driver_sql("ALTER TABLE products ADD COLUMN expires_at DATETIME")
    if "card_id" not in columns:
        await conn.exec_driver_sql("ALTER TABLE products ADD COLUMN card_id INTEGER")
    if "is_misc" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN is_misc BOOLEAN NOT NULL DEFAULT 0"
        )
    if "is_freight" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN is_freight BOOLEAN NOT NULL DEFAULT 0"
        )
    if "group_photo_ids" not in columns:
        await conn.exec_driver_sql("ALTER TABLE products ADD COLUMN group_photo_ids TEXT")
    if "order_disabled" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE products ADD COLUMN order_disabled BOOLEAN NOT NULL DEFAULT 0"
        )


async def _ensure_orders_columns(conn) -> None:
    """معادلِ _ensure_products_columns برای ستون‌های جدیدِ جدول orders (فیچر فاکتور/کارت)."""
    if engine.dialect.name == "postgresql":
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_status VARCHAR(20) NOT NULL DEFAULT 'unpaid'"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS card_id INTEGER"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoice_message_id INTEGER"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS stage INTEGER NOT NULL DEFAULT 1"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS confirm_message_id INTEGER"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS payment_mark VARCHAR(20)"
        )
        # آیدی‌های جدید تلگرام از محدوده‌ی int32 بزرگ‌تر شدن؛ ستون رو به bigint ارتقا می‌دیم
        await conn.exec_driver_sql(
            "ALTER TABLE orders ALTER COLUMN user_id TYPE BIGINT"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS invoiced_amount DOUBLE PRECISION"
        )
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN IF NOT EXISTS penalty_amount DOUBLE PRECISION NOT NULL DEFAULT 0"
        )
        return

    if engine.dialect.name != "sqlite":
        return

    result = await conn.exec_driver_sql("PRAGMA table_info(orders)")
    columns = [row[1] for row in result.fetchall()]
    if "payment_status" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN payment_status VARCHAR(20) NOT NULL DEFAULT 'unpaid'"
        )
    if "card_id" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN card_id INTEGER")
    if "invoice_message_id" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN invoice_message_id INTEGER")
    if "stage" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN stage INTEGER NOT NULL DEFAULT 1")
    if "confirm_message_id" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN confirm_message_id INTEGER")
    if "payment_mark" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN payment_mark VARCHAR(20)")
    if "invoiced_amount" not in columns:
        await conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN invoiced_amount FLOAT")
    if "penalty_amount" not in columns:
        await conn.exec_driver_sql(
            "ALTER TABLE orders ADD COLUMN penalty_amount FLOAT NOT NULL DEFAULT 0"
        )