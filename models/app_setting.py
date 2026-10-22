from sqlalchemy import Column, String

from db import Base


class AppSetting(Base):
    """تنظیمات ساده‌ی کلید/مقدار که ادمین از داخل ربات عوض می‌کنه (مثلاً کارتِ هزینه‌ی ارسال)."""

    __tablename__ = "app_settings"

    key = Column(String(100), primary_key=True)
    value = Column(String(500), nullable=True)
