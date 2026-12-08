from datetime import datetime
from pydantic import BaseModel, ConfigDict, EmailStr
from models import ReservationStatus, NotificationType


class UserRegister(BaseModel):
    name: str
    email: EmailStr
    password: str


class UserLogin(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_name: str


class ReservationCreate(BaseModel):
    table_id: int
    guests: int
    slot_start: datetime


class ReservationOut(BaseModel):
    id: int
    customer_id: int
    table_id: int
    guests: int
    slot_start: datetime
    estimated_end: datetime
    actual_seated_at: datetime | None
    actual_completed_at: datetime | None
    status: ReservationStatus

    model_config = ConfigDict(from_attributes=True)


class NotificationOut(BaseModel):
    id: int
    reservation_id: int
    type: NotificationType
    message: str
    is_responded: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TableAvailabilityOut(BaseModel):
    table_id: int
    table_number: str
    capacity: int
    status: str
    available_at: datetime


class WatchCreate(BaseModel):
    
    table_id: int
    guests: int
    slot_start: datetime | None = None