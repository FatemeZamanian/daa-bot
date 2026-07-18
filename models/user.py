from sqlalchemy import Column, BigInteger, String, Boolean, DateTime
from sqlalchemy.sql import func

from db import Base


class BotUser(Base):
    """
    هر کاربری که حداقل یک‌بار به ربات /start زده باشه، اینجا ثبت میشه.
    وجود یک ردیف برای یک آیدی، یعنی اون کاربر «شناخته‌شده»‌ست (می‌شه بهش پیوی داد).
    """

    __tablename__ = "bot_users"

    user_id = Column(BigInteger, primary_key=True)
    username = Column(String(255), nullable=True)
    full_name = Column(String(255), nullable=True)

    # اطلاعاتی که بعد از اولین خرید از کاربر گرفته میشه
    real_name = Column(String(255), nullable=True)
    address = Column(String(500), nullable=True)
    phone = Column(String(50), nullable=True)
    profile_completed = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
