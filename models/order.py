from sqlalchemy import Column, Integer, String, ForeignKey, DateTime
from sqlalchemy.sql import func

from db import Base


class Order(Base):
    __tablename__ = "orders"

    id = Column(Integer, primary_key=True)
    product_id = Column(Integer, ForeignKey("products.id"), nullable=False)

    user_id = Column(Integer, nullable=False)
    username = Column(String(255), nullable=True)
    full_name = Column(String(255), nullable=True)

    color = Column(String(100), nullable=True)
    size = Column(String(100), nullable=True)

    # active | cancelled - فقط ادمین می‌تونه لغو کنه
    status = Column(String(20), nullable=False, default="active")

    created_at = Column(DateTime(timezone=True), server_default=func.now())
