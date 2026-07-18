from sqlalchemy import Column, Integer, String, Float, Text, DateTime
from sqlalchemy.sql import func

from db import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)

    # لیست file_id عکس‌های تلگرام به صورت JSON
    images = Column(Text, nullable=True)

    # فیلدهای اختیاری - به صورت JSON لیست ذخیره می‌شن (ممکنه محصول نداشته باشدشون)
    colors = Column(Text, nullable=True)
    sizes = Column(Text, nullable=True)
    code = Column(String(100), nullable=True)  # کد یا شماره محصول

    created_at = Column(DateTime(timezone=True), server_default=func.now())