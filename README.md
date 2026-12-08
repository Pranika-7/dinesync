# DineSync — Real-Time Restaurant Reservation & Table Turnover Engine

DineSync is a full-stack restaurant table reservation system built with **FastAPI**, **SQLAlchemy**, and **MySQL**. Instead of relying on static time-slot assumptions, DineSync tracks live dining states—dynamically recalculating when occupied tables reopen based on actual guest check-in and meal completion times, backed by automated reminders and a real-time table waitlist.

## Key Features

* **Slot-Based Table Booking:** Validates party size against table capacity and blocks overlapping reservations (`409 Conflict`) across active dining windows.
* **Automated T-30 Reminders & Check-In Prompts:** A background scheduler (`APScheduler`) scans upcoming bookings every 30 seconds to dispatch 30-minute advance reminders and arrival check-in alerts.
* **Live Table Turnover Tracking:** Confirming arrival (`SEATED`) shifts the table's `estimated_end` timestamp to `actual_seated_at + avg_dine_mins`, updating availability in real time for other diners.
* **Prior & Emergency Cancellations:** Customers can cancel ahead of time or trigger an instant emergency cancellation from their arrival prompt to immediately release the table.
* **Customer Dine Completion & Auto-Fallback:** Diners mark meals `COMPLETED` to free tables early, with a 15-minute grace-period background job that auto-closes overdue sessions.
* **Table Waitlist Alerts ("Appointment Watch"):** Customers can subscribe to occupied tables (`POST /tables/watch`) and receive instant `TABLE_AVAILABLE` notifications the moment the table finishes or cancels.
* **Stateless JWT Authentication:** Secures customer accounts with `bcrypt` password hashing, `PyJWT` bearer tokens, and strict resource-ownership checks against IDOR attacks.

## Tech Stack

* **Backend:** Python, FastAPI, Uvicorn (ASGI)
* **ORM & Database:** SQLAlchemy, PyMySQL, MySQL 8.0
* **Validation & Scheduling:** Pydantic v2, APScheduler
* **Security:** PyJWT, bcrypt, python-dotenv
* **Frontend:** Vanilla JavaScript (Fetch API), HTML5, CSS3

## Reservation State Machine

| State | Trigger | Table Availability Impact |
| :--- | :--- | :--- |
| `CONFIRMED` | Customer books an open table (`POST /reservations`) | Locked from `slot_start` to `slot_start + avg_dine_mins` |
| `REMINDED` | Background job runs 30 mins before `slot_start` | Locked; reminder notification dispatched |
| `SEATED` | Customer confirms arrival (`PATCH /reservations/{id}/check-in`) | `estimated_end` updates to `now + avg_dine_mins` |
| `COMPLETED` | Customer taps Finish (`PATCH /reservations/{id}/complete`) or auto-timeout fires | Immediately `AVAILABLE`; triggers waitlist alerts |
| `CANCELLED` | Customer cancels prior to slot (`PATCH /reservations/{id}/cancel`) | Immediately `AVAILABLE`; triggers waitlist alerts |
| `EMERGENCY_CANCELLED` | Customer cancels at arrival prompt (`PATCH /reservations/{id}/emergency-cancel`) | Immediately `AVAILABLE`; triggers waitlist alerts |

## API Endpoints

| Method | Endpoint | Access | Description |
| :--- | :--- | :--- | :--- |
| `POST` | `/auth/register` | Public | Register a new customer and issue a JWT |
| `POST` | `/auth/login` | Public | Authenticate credentials and issue a JWT |
| `GET` | `/tables/availability` | Public | Check real-time or scheduled table availability |
| `POST` | `/reservations` | JWT | Book a table slot with overlap and capacity checks |
| `POST` | `/tables/watch` | JWT | Subscribe to alerts when an occupied table frees up |
| `GET` | `/my/reservations` | JWT | Retrieve the authenticated customer's bookings |
| `GET` | `/my/notifications` | JWT | Fetch reminders, check-in prompts, and waitlist alerts |
| `PATCH` | `/reservations/{id}/check-in` | JWT | Confirm arrival and recalculate live end time |
| `PATCH` | `/reservations/{id}/cancel` | JWT | Cancel an upcoming reservation |
| `PATCH` | `/reservations/{id}/emergency-cancel` | JWT | Emergency-cancel at slot time and release table |
| `PATCH` | `/reservations/{id}/complete` | JWT | Mark meal completed and notify waitlist subscribers |

## Project Structure

```text
dinesync/
├── database.py        # SQLAlchemy engine and MySQL session dependency
├── models.py          # Relational ORM models (Users, Restaurants, Tables, Reservations, Notifications, TableWatches)
├── schemas.py         # Pydantic request/response validation schemas
├── main.py            # FastAPI routes, JWT auth middleware, and APScheduler jobs
├── index.html         # Single-page frontend client with live availability polling
├── requirements.txt   # Pinned Python dependencies
├── .env.example       # Environment variable template
├── .gitignore         # Excludes .env, .venv/, and __pycache__/
└── README.md          # Project documentation
```

## Local Setup

1. **Create the MySQL database:**
   ```sql
   CREATE DATABASE dinesync;
   ```

2. **Create a virtual environment and install dependencies:**
   ```bash
   python -m venv .venv
   source .venv/Scripts/activate   # On macOS/Linux: source .venv/bin/activate
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   Copy `.env.example` to `.env` and fill in your MySQL credentials and JWT secret:
   ```env
   DATABASE_URL=mysql+pymysql://root:your_mysql_password@localhost:3306/dinesync
   SECRET_KEY=replace-with-a-random-secret-key
   ```

4. **Start the server:**
   ```bash
   uvicorn main:app --reload
   ```

5. **Open the application:**
   * **Web UI:** `http://127.0.0.1:8000/` (Demo logins: `pranika@example.com` or `arun@example.com`, password: `1234`)
   * **Interactive API Docs:** `http://127.0.0.1:8000/docs`
