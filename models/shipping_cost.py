from sqlalchemy import Column, Integer, String, Float, DateTime
from sqlalchemy.sql import func

from db import Base


class ShippingCost(Base):
    """
    هزینه‌ی روش‌های ارسالی که از قبل توسط ادمین تنظیم میشن (پست، ماهکس) و هر
    چند وقت یک‌بار ممکنه آپدیت بشن. روش‌هایی مثل «مراجعه حضوری» (همیشه رایگان)
    یا «پیک» (هزینه‌اش متغیره و هر بار توسط ادمین وارد میشه) اینجا ذخیره نمیشن.
    """

    __tablename__ = "shipping_costs"

    id = Column(Integer, primary_key=True)
    # یکی از: پست، ماهکس
    method = Column(String(50), nullable=False, unique=True)
    price = Column(Float, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())