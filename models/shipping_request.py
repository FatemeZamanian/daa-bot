from sqlalchemy import Column, Integer, BigInteger, String, Text, DateTime
from sqlalchemy.sql import func

from db import Base


class ShippingRequest(Base):
    """درخواست ارسالِ مشتری (پست/ماهکس/حضوری/پیک) که ادمین تایید یا رد می‌کنه."""

    __tablename__ = "shipping_requests"

    id = Column(Integer, primary_key=True)
    user_id = Column(BigInteger, nullable=False, index=True)
    username = Column(String(255), nullable=True)
    full_name = Column(String(255), nullable=True)
    # مشخصاتِ کاربر در لحظه‌ی درخواست
    real_name = Column(Text, nullable=True)
    phone = Column(Text, nullable=True)
    address = Column(Text, nullable=True)
    method = Column(String(50), nullable=False)
    # pending | approved | rejected
    status = Column(String(20), nullable=False, default="pending")
    created_at = Column(DateTime(timezone=True), server_default=func.now())
    decided_at = Column(DateTime(timezone=True), nullable=True)
