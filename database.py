"""
Модуль работы с базой данных (SQLite).
Хранит записи о приёмах пищи пользователей для дневника питания.
"""
import sqlite3
import datetime
from contextlib import contextmanager
from typing import Optional

DB_PATH = "data/nutrition.db"


@contextmanager
def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db():
    """Создаёт таблицы, если их ещё нет."""
    with get_connection() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS users (
                user_id INTEGER PRIMARY KEY,
                username TEXT,
                daily_goal_kcal INTEGER DEFAULT 2000,
                created_at TEXT
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS meals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                dish_name TEXT,
                calories REAL,
                proteins REAL,
                fats REAL,
                carbs REAL,
                weight_grams REAL,
                meal_date TEXT,      -- YYYY-MM-DD, для группировки по дням
                created_at TEXT,     -- полная дата-время записи
                FOREIGN KEY (user_id) REFERENCES users (user_id)
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_meals_user_date
            ON meals (user_id, meal_date)
        """)


def add_user(user_id: int, username: Optional[str]):
    with get_connection() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO users (user_id, username, created_at)
               VALUES (?, ?, ?)""",
            (user_id, username, datetime.datetime.now().isoformat())
        )


def set_daily_goal(user_id: int, goal_kcal: int):
    with get_connection() as conn:
        conn.execute(
            "UPDATE users SET daily_goal_kcal = ? WHERE user_id = ?",
            (goal_kcal, user_id)
        )


def get_daily_goal(user_id: int) -> int:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT daily_goal_kcal FROM users WHERE user_id = ?", (user_id,)
        ).fetchone()
        return row["daily_goal_kcal"] if row else 2000


def add_meal(
    user_id: int,
    dish_name: str,
    calories: float,
    proteins: float,
    fats: float,
    carbs: float,
    weight_grams: float,
):
    now = datetime.datetime.now()
    with get_connection() as conn:
        conn.execute(
            """INSERT INTO meals
               (user_id, dish_name, calories, proteins, fats, carbs,
                weight_grams, meal_date, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                user_id, dish_name, calories, proteins, fats, carbs,
                weight_grams, now.strftime("%Y-%m-%d"), now.isoformat()
            )
        )


def get_meals_for_date(user_id: int, date_str: str):
    """date_str в формате YYYY-MM-DD"""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT * FROM meals
               WHERE user_id = ? AND meal_date = ?
               ORDER BY created_at ASC""",
            (user_id, date_str)
        ).fetchall()
        return [dict(r) for r in rows]


def get_daily_summary(user_id: int, date_str: str) -> dict:
    meals = get_meals_for_date(user_id, date_str)
    total = {
        "calories": sum(m["calories"] for m in meals),
        "proteins": sum(m["proteins"] for m in meals),
        "fats": sum(m["fats"] for m in meals),
        "carbs": sum(m["carbs"] for m in meals),
        "count": len(meals),
    }
    return total


def get_last_meal_id(user_id: int) -> Optional[int]:
    with get_connection() as conn:
        row = conn.execute(
            """SELECT id FROM meals WHERE user_id = ?
               ORDER BY id DESC LIMIT 1""",
            (user_id,)
        ).fetchone()
        return row["id"] if row else None


def delete_meal(meal_id: int, user_id: int) -> bool:
    """Удаляет запись о приёме пищи (с проверкой владельца)."""
    with get_connection() as conn:
        cur = conn.execute(
            "DELETE FROM meals WHERE id = ? AND user_id = ?",
            (meal_id, user_id)
        )
        return cur.rowcount > 0


def get_history_dates(user_id: int, limit: int = 14):
    """Список последних дней, за которые есть записи."""
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT DISTINCT meal_date FROM meals
               WHERE user_id = ?
               ORDER BY meal_date DESC LIMIT ?""",
            (user_id, limit)
        ).fetchall()
        return [r["meal_date"] for r in rows]
