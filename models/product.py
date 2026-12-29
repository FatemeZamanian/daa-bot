from sqlalchemy import Column, Integer, String, Float, Text, DateTime, Boolean, ForeignKey
from sqlalchemy.sql import func

from db import Base


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True)
    title = Column(String(255), nullable=False)
    description = Column(Text, nullable=True)
    price = Column(Float, nullable=False)
    # واحد ارزی قیمت - یکی از: لیر، درهم، پوند، یورو، دلار
    currency = Column(String(20), nullable=False, default="لیر")
    # حداکثر تعداد سفارش فعال برای محصول
    max_orders = Column(Integer, nullable=True)
    # کارتی که واریزی سفارش‌های این محصول باید بهش انجام بشه
    card_id = Column(Integer, ForeignKey("payment_cards.id"), nullable=True)
    # محصولات مخفیِ کالای متفرقه (ساخته‌شده توسط «فاکتور کالای متفرقه») که هیچ‌وقت
    # تو گروه پست نمیشن و چون خودشون در لحظه‌ی ساخت تایید و فاکتور میشن، نباید تو
    # لیست تایید عادیِ ادمین نشون داده بشن
    is_misc = Column(Boolean, nullable=False, default=False)
    # فقط برای محصولاتِ باربری و هزینه‌ی ارسال (نه فاکتورِ دستیِ کالای فروشگاه)
    # - این‌ها هیچ‌وقت نباید به کانال تاییدِ محصولات پست بشن
    is_freight = Column(Boolean, nullable=False, default=False)
    # اگه True باشه، حتی اگه محصول پست‌شده و مهلتش نگذشته، دکمه‌ی سفارش نشون داده
    # نمیشه و کاربر نمی‌تونه سفارش جدید ثبت کنه - سوییچِ دستیِ ادمین (مستقل از انقضا)
    order_disabled = Column(Boolean, nullable=False, default=False)

    # لیست file_id عکس‌های تلگرام به صورت JSON
    images = Column(Text, nullable=True)

    # فیلدهای اختیاری - به صورت JSON لیست ذخیره می‌شن (ممکنه محصول نداشته باشدشون)
    colors = Column(Text, nullable=True)
    sizes = Column(Text, nullable=True)

    # زمان‌بندی ارسال در گروه - زمان به‌صورت محلی (Asia/Tehran) و بدون tzinfo ذخیره می‌شه
    scheduled_at = Column(DateTime, nullable=True)
    # مهلت ثبت سفارش - بعد از این زمان کاربران نمی‌تونن سفارش بدن (محلی، بدون tzinfo)
    expires_at = Column(DateTime, nullable=True)
    posted = Column(Boolean, nullable=False, default=False)
    group_message_id = Column(Integer, nullable=True)
    # آیدیِ پیام‌های عکسِ پست در گروه (JSON)، برای پاک کردنشون موقع غیرفعال‌سازی
    group_photo_ids = Column(Text, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())