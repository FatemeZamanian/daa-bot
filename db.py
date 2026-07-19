from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase

from config import DATABASE_URL


class Base(DeclarativeBase):
    pass


engine = create_async_engine(DATABASE_URL, echo=False)
async_session = async_sessionmaker(engine, expire_on_commit=False)


async def init_db():
    # ایمپورت مدل‌ها قبل از ساخت جدول‌ها ضروریه تا SQLAlchemy اونا رو بشناسه
    from models import product, order, user, exchange_rate  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await _ensure_products_columns(conn)


async def _ensure_products_columns(conn) -> None:
    """
    ستون‌های جدید جدول products در نسخه‌های قدیمی‌تر دیتابیس وجود ندارن.
    چون create_all فقط جدول‌های جدید رو می‌سازه (نه تغییر جدول‌های موجود)،
    این تابع در صورت نبودِ ستون، به‌صورت دستی اضافه‌اش می‌کنه.
    """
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