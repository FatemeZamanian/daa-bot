import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

DB_PATH = "shop.db"


def init_db(db_path: str = DB_PATH):
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS customers (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                phone TEXT,
                address TEXT,
                profile_completed INTEGER DEFAULT 0,
                created_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER,
                username TEXT,
                chat_id INTEGER,
                item_message_id INTEGER,
                item_text TEXT,
                created_at TEXT,
                status TEXT DEFAULT 'pending',
                handled_by TEXT
            )
            """
        )
        # مهاجرت امن برای دیتابیس‌های قدیمی‌تر که این ستون‌ها رو نداشتن
        existing_cols = {row[1] for row in conn.execute("PRAGMA table_info(orders)")}
        if "status" not in existing_cols:
            conn.execute("ALTER TABLE orders ADD COLUMN status TEXT DEFAULT 'pending'")
        if "handled_by" not in existing_cols:
            conn.execute("ALTER TABLE orders ADD COLUMN handled_by TEXT")

        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS scheduled_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                admin_id INTEGER,
                content_type TEXT,
                text TEXT,
                photo_file_id TEXT,
                keyword TEXT,
                scheduled_at TEXT,
                posted INTEGER DEFAULT 0,
                chat_id INTEGER,
                message_id INTEGER,
                created_at TEXT
            )
            """
        )
        conn.commit()


@contextmanager
def get_conn(db_path: str = DB_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_customer(user_id: int):
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM customers WHERE user_id=?", (user_id,))
        return cur.fetchone()


def upsert_customer_basic(user_id: int, username: str, full_name: str):
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO customers (user_id, username, full_name, profile_completed, created_at)
            VALUES (?, ?, ?, 0, ?)
            ON CONFLICT(user_id) DO UPDATE SET username=excluded.username
            """,
            (user_id, username, full_name, _now()),
        )
        conn.commit()


def complete_customer_profile(user_id: int, full_name: str, phone: str, address: str):
    with get_conn() as conn:
        conn.execute(
            """
            UPDATE customers
            SET full_name=?, phone=?, address=?, profile_completed=1
            WHERE user_id=?
            """,
            (full_name, phone, address, user_id),
        )
        conn.commit()


def order_exists(user_id: int, item_message_id: int) -> bool:
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT 1 FROM orders WHERE user_id=? AND item_message_id=?",
            (user_id, item_message_id),
        )
        return cur.fetchone() is not None


def add_order(user_id: int, username: str, chat_id: int, item_message_id: int, item_text: str) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO orders (user_id, username, chat_id, item_message_id, item_text, created_at, status)
            VALUES (?, ?, ?, ?, ?, ?, 'pending')
            """,
            (user_id, username, chat_id, item_message_id, item_text, _now()),
        )
        conn.commit()
        return cur.lastrowid


def get_pending_customers():
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM customers WHERE profile_completed=0")
        return cur.fetchall()


def get_all_orders():
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM orders ORDER BY created_at DESC")
        return cur.fetchall()


def get_order(order_id: int):
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM orders WHERE id=?", (order_id,))
        return cur.fetchone()


def get_orders_by_status(status: str | None = None, limit: int = 30):
    with get_conn() as conn:
        if status:
            cur = conn.execute(
                "SELECT * FROM orders WHERE status=? ORDER BY created_at DESC LIMIT ?",
                (status, limit),
            )
        else:
            cur = conn.execute(
                "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
            )
        return cur.fetchall()


def update_order_status(order_id: int, status: str, handled_by: str = ""):
    with get_conn() as conn:
        conn.execute(
            "UPDATE orders SET status=?, handled_by=? WHERE id=?",
            (status, handled_by, order_id),
        )
        conn.commit()


def get_orders_for_item(item_message_id: int):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM orders WHERE item_message_id=? ORDER BY created_at ASC",
            (item_message_id,),
        )
        return cur.fetchall()


# ---------- آیتم‌های زمان‌بندی‌شده ----------

def add_scheduled_item(
    admin_id: int,
    content_type: str,
    text: str,
    photo_file_id: str | None,
    keyword: str | None,
    scheduled_at_iso: str,
) -> int:
    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO scheduled_items
                (admin_id, content_type, text, photo_file_id, keyword, scheduled_at, posted, created_at)
            VALUES (?, ?, ?, ?, ?, ?, 0, ?)
            """,
            (admin_id, content_type, text, photo_file_id, keyword, scheduled_at_iso, _now()),
        )
        conn.commit()
        return cur.lastrowid


def get_scheduled_item(item_id: int):
    with get_conn() as conn:
        cur = conn.execute("SELECT * FROM scheduled_items WHERE id=?", (item_id,))
        return cur.fetchone()


def get_scheduled_item_by_message(chat_id: int, message_id: int):
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM scheduled_items WHERE chat_id=? AND message_id=? AND posted=1",
            (chat_id, message_id),
        )
        return cur.fetchone()


def get_unposted_items():
    with get_conn() as conn:
        cur = conn.execute(
            "SELECT * FROM scheduled_items WHERE posted=0 ORDER BY scheduled_at ASC"
        )
        return cur.fetchall()


def mark_item_posted(item_id: int, chat_id: int, message_id: int):
    with get_conn() as conn:
        conn.execute(
            "UPDATE scheduled_items SET posted=1, chat_id=?, message_id=? WHERE id=?",
            (chat_id, message_id, item_id),
        )
        conn.commit()


def delete_scheduled_item(item_id: int):
    with get_conn() as conn:
        conn.execute("DELETE FROM scheduled_items WHERE id=?", (item_id,))
        conn.commit()