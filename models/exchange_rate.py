from sqlalchemy import Column, Integer, String, Float, DateTime
from sqlalchemy.sql import func

from db import Base


class ExchangeRate(Base):
    __tablename__ = "exchange_rates"

    id = Column(Integer, primary_key=True)
    # یکی از: لیر، درهم، پوند، یورو، دلار
    currency = Column(String(20), nullable=False, unique=True)
    # نرخ تبدیل به تومان (مثلاً ۱ دلار = چند تومان)
    rate_to_toman = Column(Float, nullable=False)
    updated_at = Column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
