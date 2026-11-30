"""Patient appointment booking (dashboard schedule).

A booking is saved as a clinic visit in the `visits` table, so it also appears on the
staff schedule. Rules enforced here:
- Only weekdays (Monday to Friday), today or later.
- Only the fixed appointment times in SLOT_TIMES.
- A time that is already taken cannot be booked again (conflict check).
- A patient sees which times are taken, but never another patient's name or details.
"""
import re
from datetime import date, datetime, timezone

from common import query_all, query_one, text

BOOKING_ROLES = ("mother",)

SLOT_TIMES = [
    "09:00", "09:30", "10:00", "10:30", "11:00", "11:30", "12:00",
    "13:00", "13:30", "14:00", "14:30", "15:00", "15:30",
]

VISIT_TYPES = (
    "Prenatal check-up",
    "Blood pressure check",
    "Antenatal class",
    "Question for the care team",
)

CLINIC_LOCATION = "Bayview Women's Health"
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _today():
    return datetime.now(timezone.utc).date()


def _parse_day(value):
    """Returns a date for a weekday today or later, or an error dict."""
    if not DATE_RE.fullmatch(str(value or "")):
        return None, {"status": 400, "error": "Please choose a date."}
    try:
        day = date.fromisoformat(value)
    except ValueError:
        return None, {"status": 400, "error": "Please choose a valid date."}
    if day < _today():
        return None, {"status": 400, "error": "You cannot book a date in the past."}
    if day.weekday() > 4:
        return None, {"status": 400, "error": "Appointments are on weekdays (Monday to Friday)."}
    return day, None


def availability(db, user, day_value):
    """Returns every appointment time for the day, with its status.
    status: 'free' (can book), 'booked' (taken by someone else, no details), 'yours' (your own)."""
    day, error = _parse_day(day_value)
    if error:
        return error
    rows = query_all(
        db,
        "SELECT starts_at, created_by FROM visits WHERE starts_on = ?",
        (day.isoformat(),),
    )
    taken = {row["starts_at"]: row["created_by"] for row in rows}
    slots = []
    for time in SLOT_TIMES:
        if time not in taken:
            status = "free"
        elif taken[time] == user["email"]:
            status = "yours"
        else:
            status = "booked"
        slots.append({"time": time, "status": status})
    return {"date": day.isoformat(), "slots": slots}


def book(db, user, data):
    """Books a time for the signed-in patient. Returns {"booking": ...} or {"status", "error"}."""
    day, error = _parse_day(data.get("date"))
    if error:
        return error
    time = str(data.get("time") or "")
    if time not in SLOT_TIMES:
        return {"status": 400, "error": "Please choose one of the listed times."}
    visit_type = text(data.get("visitType"))
    if visit_type not in VISIT_TYPES:
        return {"status": 400, "error": "Please choose a visit type."}
    if query_one(db, "SELECT id FROM visits WHERE starts_on = ? AND starts_at = ?", (day.isoformat(), time)):
        return {"status": 409, "error": "That time is already booked. Please choose another time."}
    cursor = db.execute(
        """
        INSERT INTO visits (patient_id, patient_name, starts_on, starts_at, title, clinician, location, room, status, created_by)
        VALUES (NULL, ?, ?, ?, ?, '', ?, '', 'scheduled', ?)
        """,
        (user["name"], day.isoformat(), time, visit_type, CLINIC_LOCATION, user["email"]),
    )
    row = query_one(db, "SELECT id, starts_on, starts_at, title, location FROM visits WHERE id = ?", (cursor.lastrowid,))
    return {"booking": row}


def my_bookings(db, user):
    return query_all(
        db,
        """SELECT id, starts_on, starts_at, title, location FROM visits
           WHERE created_by = ? AND starts_on >= ? ORDER BY starts_on, starts_at""",
        (user["email"], _today().isoformat()),
    )
