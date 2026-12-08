from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import bcrypt
import jwt
from fastapi import FastAPI, Depends, HTTPException
from fastapi.responses import FileResponse
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy import text
from sqlalchemy.orm import Session
from apscheduler.schedulers.background import BackgroundScheduler

import os
from dotenv import load_dotenv

load_dotenv()

SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("SECRET_KEY is missing in .env")
ALGORITHM = "HS256"

from database import engine, SessionLocal, Base, get_db
from models import (
    User, Restaurant, DiningTable, Reservation, Notification, TableWatch,
    ReservationStatus, NotificationType
)
from schemas import (
    UserRegister, UserLogin, TokenOut,
    ReservationCreate, WatchCreate, ReservationOut, NotificationOut, TableAvailabilityOut
)

SECRET_KEY = "dinesync-secret-key-replace-in-production"
ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login")

ACTIVE_STATUSES = [
    ReservationStatus.CONFIRMED,
    ReservationStatus.REMINDED,
    ReservationStatus.SEATED,
]


# --- Security Helpers ---
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_token(user_id: int) -> str:
    payload = {
        "sub": str(user_id),
        "exp": datetime.now(timezone.utc) + timedelta(hours=12),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db),
) -> User:
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        user_id = int(payload["sub"])
    except Exception:
        raise HTTPException(status_code=401, detail="Invalid or expired login session")

    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user


# --- Waitlist Notification Helper ---
def notify_waitlist(table_id: int, freed_reservation_id: int, db: Session):
    watches = db.query(TableWatch).filter(
        TableWatch.table_id == table_id,
        TableWatch.is_active == True,
    ).all()
    if not watches:
        return

    table = db.query(DiningTable).filter(DiningTable.id == table_id).first()
    for w in watches:
        w.is_active = False
        db.add(Notification(
            reservation_id=freed_reservation_id,
            customer_id=w.customer_id,
            type=NotificationType.TABLE_AVAILABLE,
            message=f"Table {table.table_number} is now free! Book it now before someone else grabs it."
        ))


# --- Background Scheduler ---
def process_scheduled_tasks():
    db = SessionLocal()
    now = datetime.now()
    try:
        upcoming = db.query(Reservation).filter(
            Reservation.status == ReservationStatus.CONFIRMED,
            Reservation.reminder_sent == False,
            Reservation.slot_start > now,
            Reservation.slot_start <= now + timedelta(minutes=30),
        ).all()

        for res in upcoming:
            res.status = ReservationStatus.REMINDED
            res.reminder_sent = True
            db.add(Notification(
                reservation_id=res.id,
                customer_id=res.customer_id,
                type=NotificationType.REMINDER_30M,
                message=f"Reminder: Your table booking is at {res.slot_start.strftime('%H:%M')}. Cancel prior if plans change."
            ))

        due_for_checkin = db.query(Reservation).filter(
            Reservation.status.in_([ReservationStatus.CONFIRMED, ReservationStatus.REMINDED]),
            Reservation.checkin_sent == False,
            Reservation.slot_start <= now,
        ).all()

        for res in due_for_checkin:
            res.checkin_sent = True
            db.add(Notification(
                reservation_id=res.id,
                customer_id=res.customer_id,
                type=NotificationType.ARRIVAL_CHECKIN,
                message="It's your reservation time! Have you arrived at the table? (Check in or Emergency Cancel)"
            ))

        overdue_seated = db.query(Reservation).filter(
            Reservation.status == ReservationStatus.SEATED,
            Reservation.estimated_end + timedelta(minutes=15) <= now,
        ).all()

        for res in overdue_seated:
            res.status = ReservationStatus.COMPLETED
            res.actual_completed_at = now
            notify_waitlist(res.table_id, res.id, db)

        db.commit()
    finally:
        db.close()


# --- Startup Seed & Lifecycle ---
def seed_sample_data():
    db = SessionLocal()
    try:
        if db.query(Restaurant).first():
            return
        restaurant = Restaurant(name="DineSync Bistro", avg_dine_mins=60)
        db.add(restaurant)
        db.flush()

        db.add_all([
            DiningTable(restaurant_id=restaurant.id, table_number="T1", capacity=2),
            DiningTable(restaurant_id=restaurant.id, table_number="T2", capacity=4),
            DiningTable(restaurant_id=restaurant.id, table_number="T3", capacity=6),
            User(name="Pranika", email="pranika@example.com", hashed_password=hash_password("1234")),
            User(name="Arun", email="arun@example.com", hashed_password=hash_password("1234")),
        ])
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    with engine.begin() as conn:
        conn.execute(text(
            "ALTER TABLE notifications MODIFY COLUMN type "
            "ENUM('REMINDER_30M', 'ARRIVAL_CHECKIN', 'TABLE_AVAILABLE') NOT NULL"
        ))
    seed_sample_data()
    scheduler = BackgroundScheduler()
    scheduler.add_job(process_scheduled_tasks, "interval", seconds=30)
    scheduler.start()
    yield
    scheduler.shutdown()


app = FastAPI(title="DineSync API", lifespan=lifespan)


# --- Public Routes ---
@app.get("/")
def home():
    return FileResponse("index.html")


@app.post("/auth/register", response_model=TokenOut)
def register(data: UserRegister, db: Session = Depends(get_db)):
    if db.query(User).filter(User.email == data.email).first():
        raise HTTPException(status_code=400, detail="Email already registered")
    user = User(
        name=data.name,
        email=data.email,
        hashed_password=hash_password(data.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return TokenOut(access_token=create_token(user.id), user_name=user.name)


@app.post("/auth/login", response_model=TokenOut)
def login(data: UserLogin, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.email == data.email).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    return TokenOut(access_token=create_token(user.id), user_name=user.name)


@app.get("/tables/availability", response_model=list[TableAvailabilityOut])
def check_table_availability(at_time: datetime | None = None, db: Session = Depends(get_db)):
    check_time = (at_time or datetime.now()).replace(tzinfo=None)
    tables = db.query(DiningTable).all()
    results = []

    for table in tables:
        active_res = db.query(Reservation).filter(
            Reservation.table_id == table.id,
            Reservation.status.in_(ACTIVE_STATUSES),
            Reservation.slot_start <= check_time,
            Reservation.estimated_end > check_time,
        ).first()

        results.append(TableAvailabilityOut(
            table_id=table.id,
            table_number=table.table_number,
            capacity=table.capacity,
            status="OCCUPIED" if active_res else "AVAILABLE",
            available_at=active_res.estimated_end if active_res else check_time,
        ))
    return results


# --- Protected Customer Routes (JWT Required) ---
@app.post("/tables/watch")
def watch_table(
    data: WatchCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    table = db.query(DiningTable).filter(DiningTable.id == data.table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if data.guests > table.capacity:
        raise HTTPException(status_code=400, detail=f"Table {table.table_number} seats max {table.capacity}")

    check_time = (data.slot_start or datetime.now()).replace(tzinfo=None)
    active_res = db.query(Reservation).filter(
        Reservation.table_id == table.id,
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.slot_start <= check_time,
        Reservation.estimated_end > check_time,
    ).first()
    if not active_res:
        raise HTTPException(status_code=400, detail=f"Table {table.table_number} is already free—book it directly!")

    existing = db.query(TableWatch).filter(
        TableWatch.customer_id == current_user.id,
        TableWatch.table_id == data.table_id,
        TableWatch.is_active == True,
    ).first()
    if existing:
        raise HTTPException(status_code=400, detail=f"Already watching {table.table_number}")

    db.add(TableWatch(customer_id=current_user.id, table_id=data.table_id, guests=data.guests))
    db.commit()
    return {"message": f"Appointment set! We'll notify you as soon as {table.table_number} finishes."}


@app.post("/reservations", response_model=ReservationOut)
def book_table(
    data: ReservationCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    slot_start = data.slot_start.replace(tzinfo=None)
    table = db.query(DiningTable).filter(DiningTable.id == data.table_id).first()
    if not table:
        raise HTTPException(status_code=404, detail="Table not found")
    if data.guests > table.capacity:
        raise HTTPException(status_code=400, detail=f"Table {table.table_number} seats max {table.capacity}")

    estimated_end = slot_start + timedelta(minutes=table.restaurant.avg_dine_mins)
    conflict = db.query(Reservation).filter(
        Reservation.table_id == table.id,
        Reservation.status.in_(ACTIVE_STATUSES),
        Reservation.slot_start < estimated_end,
        Reservation.estimated_end > slot_start,
    ).first()
    if conflict:
        raise HTTPException(
            status_code=409,
            detail=f"Table occupied until {conflict.estimated_end.strftime('%Y-%m-%d %H:%M')}"
        )

    reservation = Reservation(
        customer_id=current_user.id,
        table_id=data.table_id,
        guests=data.guests,
        slot_start=slot_start,
        estimated_end=estimated_end,
    )
    db.add(reservation)
    db.commit()
    db.refresh(reservation)
    return reservation


@app.get("/my/reservations", response_model=list[ReservationOut])
def my_reservations(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Reservation).filter(
        Reservation.customer_id == current_user.id
    ).order_by(Reservation.slot_start.desc()).all()


@app.get("/my/notifications", response_model=list[NotificationOut])
def my_notifications(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    return db.query(Notification).filter(
        Notification.customer_id == current_user.id
    ).order_by(Notification.created_at.desc()).all()


def get_owned_reservation(reservation_id: int, user_id: int, db: Session) -> Reservation:
    res = db.query(Reservation).filter(Reservation.id == reservation_id).first()
    if not res:
        raise HTTPException(status_code=404, detail="Reservation not found")
    if res.customer_id != user_id:
        raise HTTPException(status_code=403, detail="Not authorized for this reservation")
    return res


@app.patch("/reservations/{reservation_id}/check-in", response_model=ReservationOut)
def confirm_arrival(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = get_owned_reservation(reservation_id, current_user.id, db)
    if res.status not in [ReservationStatus.CONFIRMED, ReservationStatus.REMINDED]:
        raise HTTPException(status_code=400, detail=f"Cannot check in from status {res.status}")

    now = datetime.now()
    res.status = ReservationStatus.SEATED
    res.actual_seated_at = now
    res.estimated_end = now + timedelta(minutes=res.table.restaurant.avg_dine_mins)

    db.query(Notification).filter(
        Notification.reservation_id == res.id,
        Notification.type == NotificationType.ARRIVAL_CHECKIN,
    ).update({"is_responded": True})

    db.commit()
    db.refresh(res)
    return res


@app.patch("/reservations/{reservation_id}/cancel", response_model=ReservationOut)
def cancel_prior(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = get_owned_reservation(reservation_id, current_user.id, db)
    if res.status not in [ReservationStatus.CONFIRMED, ReservationStatus.REMINDED]:
        raise HTTPException(status_code=400, detail=f"Cannot cancel from status {res.status}")

    res.status = ReservationStatus.CANCELLED
    res.estimated_end = datetime.now()
    notify_waitlist(res.table_id, res.id, db)
    db.commit()
    db.refresh(res)
    return res


@app.patch("/reservations/{reservation_id}/emergency-cancel", response_model=ReservationOut)
def emergency_cancel(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = get_owned_reservation(reservation_id, current_user.id, db)
    if res.status not in [ReservationStatus.CONFIRMED, ReservationStatus.REMINDED]:
        raise HTTPException(status_code=400, detail=f"Cannot emergency-cancel from status {res.status}")

    res.status = ReservationStatus.EMERGENCY_CANCELLED
    res.estimated_end = datetime.now()

    db.query(Notification).filter(
        Notification.reservation_id == res.id,
        Notification.type == NotificationType.ARRIVAL_CHECKIN,
    ).update({"is_responded": True})

    notify_waitlist(res.table_id, res.id, db)
    db.commit()
    db.refresh(res)
    return res


@app.patch("/reservations/{reservation_id}/complete", response_model=ReservationOut)
def complete_dine(
    reservation_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    res = get_owned_reservation(reservation_id, current_user.id, db)
    if res.status != ReservationStatus.SEATED:
        raise HTTPException(status_code=400, detail="Only a SEATED reservation can be marked completed")

    now = datetime.now()
    res.status = ReservationStatus.COMPLETED
    res.actual_completed_at = now
    res.estimated_end = now

    notify_waitlist(res.table_id, res.id, db)
    db.commit()
    db.refresh(res)
    return res