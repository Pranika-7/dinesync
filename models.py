import enum
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Enum, ForeignKey
from sqlalchemy.orm import relationship
from database import Base


class ReservationStatus(str, enum.Enum):
    CONFIRMED = "CONFIRMED"
    REMINDED = "REMINDED"
    SEATED = "SEATED"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"
    EMERGENCY_CANCELLED = "EMERGENCY_CANCELLED"


class NotificationType(str, enum.Enum):
    REMINDER_30M = "REMINDER_30M"
    ARRIVAL_CHECKIN = "ARRIVAL_CHECKIN"
    TABLE_AVAILABLE = "TABLE_AVAILABLE"


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    email = Column(String(150), unique=True, nullable=False)
    hashed_password = Column(String(255), nullable=False)


class Restaurant(Base):
    __tablename__ = "restaurants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    avg_dine_mins = Column(Integer, default=60, nullable=False)

    tables = relationship("DiningTable", back_populates="restaurant")


class DiningTable(Base):
    __tablename__ = "tables"

    id = Column(Integer, primary_key=True, index=True)
    restaurant_id = Column(Integer, ForeignKey("restaurants.id"), nullable=False)
    table_number = Column(String(20), nullable=False)
    capacity = Column(Integer, nullable=False)

    restaurant = relationship("Restaurant", back_populates="tables")


class Reservation(Base):
    __tablename__ = "reservations"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    table_id = Column(Integer, ForeignKey("tables.id"), nullable=False)
    guests = Column(Integer, nullable=False)

    slot_start = Column(DateTime, nullable=False, index=True)
    estimated_end = Column(DateTime, nullable=False, index=True)
    actual_seated_at = Column(DateTime, nullable=True)
    actual_completed_at = Column(DateTime, nullable=True)

    status = Column(Enum(ReservationStatus), default=ReservationStatus.CONFIRMED, nullable=False)
    reminder_sent = Column(Boolean, default=False, nullable=False)
    checkin_sent = Column(Boolean, default=False, nullable=False)

    table = relationship("DiningTable")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(Integer, primary_key=True, index=True)
    reservation_id = Column(Integer, ForeignKey("reservations.id"), nullable=False)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    type = Column(Enum(NotificationType), nullable=False)
    message = Column(String(255), nullable=False)
    is_responded = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)


class TableWatch(Base):
    __tablename__ = "table_watches"

    id = Column(Integer, primary_key=True, index=True)
    customer_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    table_id = Column(Integer, ForeignKey("tables.id"), nullable=False)
    guests = Column(Integer, nullable=False)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=datetime.now, nullable=False)