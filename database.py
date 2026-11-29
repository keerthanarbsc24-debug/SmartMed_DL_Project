import sqlite3
import os
import json
from datetime import date, datetime, timedelta

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "smartmed.db")
IMAGE_FOLDER = os.path.join(BASE_DIR, "medicine_images")
os.makedirs(IMAGE_FOLDER, exist_ok=True)


def get_connection():
    conn = sqlite3.connect(DATABASE_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def initialize_database():
    conn = get_connection()
    cursor = conn.cursor()
    cursor.execute("""CREATE TABLE IF NOT EXISTS family_members (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        relationship TEXT, age INTEGER, notes TEXT,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    )""")
    cursor.execute("""CREATE TABLE IF NOT EXISTS medicines (
        id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL,
        brand TEXT, strength TEXT, category TEXT, batch_number TEXT,
        expiry_date TEXT, purchase_date TEXT, quantity INTEGER DEFAULT 0,
        low_stock_limit INTEGER DEFAULT 5, family_member_id INTEGER,
        notes TEXT, images TEXT, created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        FOREIGN KEY (family_member_id) REFERENCES family_members(id) ON DELETE SET NULL
    )""")
    # Safe, idempotent schema migration. Existing medicines remain occasional by default.
    existing = {row[1] for row in cursor.execute("PRAGMA table_info(medicines)").fetchall()}
    additions = {
        "daily_tracking": "INTEGER NOT NULL DEFAULT 0",
        "dose_quantity": "REAL NOT NULL DEFAULT 1",
        "doses_per_day": "INTEGER NOT NULL DEFAULT 1",
        "schedule_times": "TEXT NOT NULL DEFAULT '[]'",
    }
    for column, definition in additions.items():
        if column not in existing:
            cursor.execute(f"ALTER TABLE medicines ADD COLUMN {column} {definition}")
    cursor.execute("""CREATE TABLE IF NOT EXISTS medication_logs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        medicine_id INTEGER NOT NULL,
        scheduled_date TEXT NOT NULL,
        scheduled_time TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'Pending',
        dose_quantity REAL NOT NULL DEFAULT 1,
        recorded_at TEXT,
        UNIQUE(medicine_id, scheduled_date, scheduled_time),
        FOREIGN KEY (medicine_id) REFERENCES medicines(id) ON DELETE CASCADE
    )""")
    conn.commit()
    conn.close()


def add_family_member(name, relationship, age, notes):
    with get_connection() as conn:
        conn.execute("INSERT INTO family_members(name, relationship, age, notes) VALUES (?, ?, ?, ?)", (name, relationship, age, notes))


def get_family_members():
    with get_connection() as conn:
        return conn.execute("SELECT * FROM family_members ORDER BY name ASC").fetchall()


def get_family_member_by_id(member_id):
    with get_connection() as conn:
        return conn.execute("SELECT * FROM family_members WHERE id=?", (member_id,)).fetchone()


def update_family_member(member_id, name, relationship, age, notes):
    with get_connection() as conn:
        conn.execute("UPDATE family_members SET name=?, relationship=?, age=?, notes=? WHERE id=?", (name, relationship, age, notes, member_id))


def delete_family_member(member_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM family_members WHERE id=?", (member_id,))


def add_medicine(name, brand, strength, category, batch_number, expiry_date, purchase_date,
                 quantity, low_stock_limit, family_member_id, notes, images,
                 daily_tracking=False, dose_quantity=1, doses_per_day=1, schedule_times=None):
    images_json = json.dumps(images or [])
    schedule_json = json.dumps(schedule_times or [])
    with get_connection() as conn:
        conn.execute("""INSERT INTO medicines(
            name, brand, strength, category, batch_number, expiry_date, purchase_date,
            quantity, low_stock_limit, family_member_id, notes, images,
            daily_tracking, dose_quantity, doses_per_day, schedule_times
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (name, brand, strength, category, batch_number, expiry_date, purchase_date,
         quantity, low_stock_limit, family_member_id, notes, images_json,
         int(bool(daily_tracking)), float(dose_quantity), int(doses_per_day), schedule_json))



def update_medicine_details(medicine_id, name, brand, strength, category, batch_number,
                            expiry_date, purchase_date, quantity, low_stock_limit,
                            family_member_id, notes, daily_tracking=False,
                            dose_quantity=1, doses_per_day=1, schedule_times=None):
    """Update medicine details without changing saved images or medication logs."""
    with get_connection() as conn:
        conn.execute("""UPDATE medicines SET
            name=?, brand=?, strength=?, category=?, batch_number=?,
            expiry_date=?, purchase_date=?, quantity=?, low_stock_limit=?,
            family_member_id=?, notes=?, daily_tracking=?, dose_quantity=?,
            doses_per_day=?, schedule_times=?
            WHERE id=?""",
            (name, brand, strength, category, batch_number, expiry_date,
             purchase_date, int(quantity), int(low_stock_limit), family_member_id,
             notes, int(bool(daily_tracking)), float(dose_quantity),
             int(doses_per_day), json.dumps(schedule_times or []), medicine_id))


def update_medicine_tracking(medicine_id, daily_tracking, dose_quantity=1, doses_per_day=1, schedule_times=None):
    with get_connection() as conn:
        conn.execute("UPDATE medicines SET daily_tracking=?, dose_quantity=?, doses_per_day=?, schedule_times=? WHERE id=?",
                     (int(bool(daily_tracking)), float(dose_quantity), int(doses_per_day), json.dumps(schedule_times or []), medicine_id))


def get_medicines():
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medicines ORDER BY created_at DESC").fetchall()


def get_medicine_by_id(medicine_id):
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medicines WHERE id=?", (medicine_id,)).fetchone()


def update_medicine_quantity(medicine_id, quantity):
    with get_connection() as conn:
        conn.execute("UPDATE medicines SET quantity=? WHERE id=?", (quantity, medicine_id))


def delete_medicine(medicine_id):
    with get_connection() as conn:
        conn.execute("DELETE FROM medicines WHERE id=?", (medicine_id,))


def save_medicine_images(uploaded_images):
    saved_image_paths = []
    for image in uploaded_images or []:
        original_name = getattr(image, "name", "medicine_image.jpg")
        extension = os.path.splitext(original_name)[1].lower()
        if extension not in (".jpg", ".jpeg", ".png"):
            extension = ".jpg"
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
        image_path = os.path.join(IMAGE_FOLDER, f"medicine_{stamp}{extension}")
        image_bytes = image.getvalue() if hasattr(image, "getvalue") else image if isinstance(image, bytes) else image.read()
        with open(image_path, "wb") as f:
            f.write(image_bytes)
        saved_image_paths.append(image_path)
    return saved_image_paths


def get_dashboard_stats():
    today = date.today().isoformat()
    future = (date.today() + timedelta(days=30)).isoformat()
    with get_connection() as conn:
        total = conn.execute("SELECT COUNT(*) FROM medicines").fetchone()[0]
        members = conn.execute("SELECT COUNT(*) FROM family_members").fetchone()[0]
        low = conn.execute("SELECT COUNT(*) FROM medicines WHERE daily_tracking=1 AND quantity<=low_stock_limit").fetchone()[0]
        expired = conn.execute("SELECT COUNT(*) FROM medicines WHERE expiry_date IS NOT NULL AND expiry_date!='' AND expiry_date<?", (today,)).fetchone()[0]
        soon = conn.execute("SELECT COUNT(*) FROM medicines WHERE expiry_date IS NOT NULL AND expiry_date!='' AND expiry_date>=? AND expiry_date<=?", (today, future)).fetchone()[0]
    return {"total_medicines": total, "total_members": members, "low_stock": low, "expired": expired, "expiring_soon": soon}


def get_expiring_medicines(days=30):
    today, future = date.today().isoformat(), (date.today()+timedelta(days=days)).isoformat()
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medicines WHERE expiry_date IS NOT NULL AND expiry_date!='' AND expiry_date>=? AND expiry_date<=? ORDER BY expiry_date", (today, future)).fetchall()


def get_low_stock_medicines():
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medicines WHERE daily_tracking=1 AND quantity<=low_stock_limit ORDER BY quantity ASC").fetchall()


def get_daily_logs(target_date=None):
    target_date = target_date or date.today().isoformat()
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medication_logs WHERE scheduled_date=?", (target_date,)).fetchall()


def record_dose(medicine_id, scheduled_date, scheduled_time, status, dose_quantity):
    """Record dose once. Deduct stock only on first transition to Taken."""
    now = datetime.now().isoformat(timespec="seconds")
    with get_connection() as conn:
        conn.execute("BEGIN IMMEDIATE")
        old = conn.execute("SELECT status FROM medication_logs WHERE medicine_id=? AND scheduled_date=? AND scheduled_time=?", (medicine_id, scheduled_date, scheduled_time)).fetchone()
        if old and old["status"] == "Taken":
            # Prevent duplicate stock deductions for the same scheduled dose.
            conn.commit()
            return False
        conn.execute("""INSERT INTO medication_logs(medicine_id, scheduled_date, scheduled_time, status, dose_quantity, recorded_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(medicine_id, scheduled_date, scheduled_time) DO UPDATE SET status=excluded.status, dose_quantity=excluded.dose_quantity, recorded_at=excluded.recorded_at""",
            (medicine_id, scheduled_date, scheduled_time, status, dose_quantity, now))
        if status == "Taken":
            conn.execute("UPDATE medicines SET quantity=MAX(0, quantity-?) WHERE id=?", (dose_quantity, medicine_id))
        conn.commit()
        return True


def get_medication_history(medicine_id, limit=30):
    with get_connection() as conn:
        return conn.execute("SELECT * FROM medication_logs WHERE medicine_id=? ORDER BY scheduled_date DESC, scheduled_time DESC LIMIT ?", (medicine_id, limit)).fetchall()

initialize_database()
