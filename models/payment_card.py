from sqlalchemy import Column, Integer, String, BigInteger, Boolean, DateTime
from sqlalchemy.sql import func

from db import Base


class PaymentCard(Base):
    """
    هر ردیف یعنی یک شماره کارت که سفارش‌ها می‌تونن باهاش پرداخت بشن.
    هر کارت به یک گروه/کانال (chat_id) وصله که رسیدهای همون کارت توش جمع میشه.
    """

    __tablename__ = "payment_cards"

    id = Column(Integer, primary_key=True)
    # برچسب کوتاه برای شناسایی راحتِ ادمین، مثلا «کارت ملی - حساب اصلی»
    title = Column(String(255), nullable=False)
    card_number = Column(String(50), nullable=False)
    holder_name = Column(String(255), nullable=True)
    # آیدی عددی گروه یا کانالی که رسیدهای این کارت باید فوروارد بشه
    chat_id = Column(BigInteger, nullable=False)
    # کارت‌های غیرفعال از لیست انتخاب موقع ساخت محصول حذف میشن ولی رکوردشون
    # (برای سفارش‌های قدیمی‌ای که بهشون وصلن) نگه داشته میشه
    is_active = Column(Boolean, nullable=False, default=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now())
