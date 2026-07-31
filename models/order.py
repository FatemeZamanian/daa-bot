from sqlalchemy import Column, Integer, BigInteger, String, ForeignKey, DateTime, Float
from sqlalchemy.sql import func

from db import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)

    user_id = Column(BigInteger, nullable=False)
    username = Column(String(255), nullable=True)
    full_name = Column(String(255), nullable=True)

    color = Column(String(100), nullable=True)
    size = Column(String(100), nullable=True)

    # active | cancelled - فقط ادمین می‌تونه لغو کنه
    status = Column(String(20), nullable=False, default="active")

    # unpaid (تازه ثبت‌شده) | invoiced (ادمین تایید کرده و فاکتور ارسال شده) | paid (رسید دریافت شده)
    # این ستون به نفع «stage» زیر نگه داشته شده ولی دیگه فعالانه استفاده نمیشه
    payment_status = Column(String(20), nullable=False, default="unpaid")

    # مرحله‌ی سفارش در چرخه‌ی کامل:
    # 1=انتخاب توسط کاربر | 2=تایید توسط ادمین | 3=فاکتور ارسال شده | 4=رسید ارسال شده
    # 5=باربری دریافت رسید | 6=باربری پرداخت شده | 7=بسته ارسال شده  (۵ تا ۷ فعلاً استفاده نمیشن)
    stage = Column(Integer, nullable=False, default=1)
    # کارتی که فاکتور این سفارش باهاش صادر شده (موقع تایید ادمین ثبت میشه)
    card_id = Column(Integer, ForeignKey("payment_cards.id"), nullable=True)
    # آیدی پیامِ فاکتور که در پیوی کاربر ارسال شده - برای تشخیص رسید از روی ریپلای
    invoice_message_id = Column(Integer, nullable=True)
    # آیدی پیامِ این سفارش تو کانال تاییدی‌ها - برای آپدیت کردن تیک/ضربدر کنار یوزرنیم
    confirm_message_id = Column(Integer, nullable=True)
    # None (هنوز مشخص نشده) | verified (تیک خورده) | rejected (ضربدر خورده)
    payment_mark = Column(String(20), nullable=True)

    # مبلغ به تومان که موقع صدور فاکتور برای همین سفارش محاسبه و ذخیره شد (برای
    # اینکه بعداً، حتی اگه نرخ ارز عوض بشه، مبلغ فاکتورِ قدیمی درست نمایش داده بشه)
    invoiced_amount = Column(Float, nullable=True)
    # مجموع جریمه‌ای که ادمین از «فاکتورهای پرداخت‌نشده» روی این سفارش اعمال کرده
    penalty_amount = Column(Float, nullable=False, default=0)

    created_at = Column(DateTime(timezone=True), server_default=func.now())