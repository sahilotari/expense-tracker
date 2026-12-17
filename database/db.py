import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

from werkzeug.security import generate_password_hash

DB_PATH = Path(__file__).resolve().parent.parent / "expense_tracker.db"


def get_db():
    """Return a new connection. The caller is responsible for closing it."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db():
    """Create the tables if they do not exist."""
    # "with conn" commits or rolls back; closing() closes the connection.
    with closing(get_db()) as conn, conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id            INTEGER PRIMARY KEY AUTOINCREMENT,
                name          TEXT NOT NULL,
                email         TEXT UNIQUE NOT NULL,
                password_hash TEXT NOT NULL,
                created_at    TEXT DEFAULT (datetime('now'))
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS expenses (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id     INTEGER NOT NULL,
                amount      REAL NOT NULL,
                category    TEXT NOT NULL,
                date        TEXT NOT NULL,
                description TEXT,
                created_at  TEXT DEFAULT (datetime('now')),
                FOREIGN KEY (user_id) REFERENCES users (id)
            )
            """
        )


def create_user(name, email, password):
    """Insert a user and return its id, or None if the email is taken."""
    password_hash = generate_password_hash(password, method="pbkdf2:sha256")
    try:
        with closing(get_db()) as conn, conn:
            return conn.execute(
                "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
                (name, email, password_hash),
            ).lastrowid
    except sqlite3.IntegrityError:
        return None


def get_user_by_email(email):
    """Return the user row for this email, or None if there is no such user."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, name, email, password_hash FROM users WHERE email = ?",
            (email,),
        ).fetchone()


def get_user_by_id(user_id):
    """Return the user row (id, name, email, created_at), or None."""
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, name, email, created_at FROM users WHERE id = ?",
            (user_id,),
        ).fetchone()


def create_expense(user_id, amount, category, expense_date, description):
    """Insert an expense and return its id, or None if the user no longer exists.

    expense_date is an ISO "YYYY-MM-DD" string; description may be None.
    """
    try:
        with closing(get_db()) as conn, conn:
            return conn.execute(
                "INSERT INTO expenses (user_id, amount, category, date, description) "
                "VALUES (?, ?, ?, ?, ?)",
                (user_id, amount, category, expense_date, description),
            ).lastrowid
    except sqlite3.IntegrityError:
        # Foreign key failure: the session points at a deleted user.
        return None


def get_expense(expense_id, user_id):
    """Return the expense row if it exists and belongs to this user, else None."""
    try:
        with closing(get_db()) as conn:
            return conn.execute(
                "SELECT id, amount, category, date, description FROM expenses "
                "WHERE id = ? AND user_id = ?",
                (expense_id, user_id),
            ).fetchone()
    except OverflowError:
        # The id is too large for a SQLite integer, so no such row can exist.
        return None


def update_expense(expense_id, user_id, amount, category, expense_date, description):
    """Update one of this user's expenses. Return True if a row was updated.

    Arguments match create_expense(); a missing or foreign expense returns False.
    """
    with closing(get_db()) as conn, conn:
        cur = conn.execute(
            "UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? "
            "WHERE id = ? AND user_id = ?",
            (amount, category, expense_date, description, expense_id, user_id),
        )
        return cur.rowcount == 1


def delete_expense(expense_id, user_id):
    """Delete one of this user's expenses. Return True if a row was deleted.

    A missing or foreign expense returns False.
    """
    with closing(get_db()) as conn, conn:
        cur = conn.execute(
            "DELETE FROM expenses WHERE id = ? AND user_id = ?",
            (expense_id, user_id),
        )
        return cur.rowcount == 1


# ==== SECTION A: recent transactions ====
def get_recent_expenses(user_id, limit=10, start=None, end=None):
    """Return this user's newest expense rows (id, date, description, category, amount).

    start / end are optional inclusive ISO date bounds ("YYYY-MM-DD").
    """
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT id, date, description, category, amount FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?) "
            "ORDER BY date DESC, id DESC LIMIT ?",
            (user_id, start, start, end, end, limit),
        ).fetchall()
# ==== END SECTION A ====


# ==== SECTION B: summary stats ====
def get_expense_summary(user_id, start=None, end=None):
    """Return a row with total_spent and transaction_count for this user's expenses.

    start / end are optional inclusive ISO date bounds ("YYYY-MM-DD").
    """
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT COALESCE(SUM(amount), 0) AS total_spent, "
            "COUNT(*) AS transaction_count "
            "FROM expenses WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?)",
            (user_id, start, start, end, end),
        ).fetchone()
# ==== END SECTION B ====


# ==== SECTION C: category breakdown ====
def get_category_totals(user_id, start=None, end=None):
    """Return (category, amount) rows for this user, largest total first.

    start / end are optional inclusive ISO date bounds ("YYYY-MM-DD").
    """
    with closing(get_db()) as conn:
        return conn.execute(
            "SELECT category, SUM(amount) AS amount FROM expenses "
            "WHERE user_id = ? "
            "AND (? IS NULL OR date >= ?) "
            "AND (? IS NULL OR date <= ?) "
            "GROUP BY category "
            "ORDER BY ROUND(SUM(amount), 2) DESC, category ASC",
            (user_id, start, start, end, end),
        ).fetchall()
# ==== END SECTION C ====


def seed_db():
    """Insert the demo user and sample expenses if there are no users yet."""
    with closing(get_db()) as conn, conn:
        if conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():
            return

        # scrypt, Werkzeug's default, is missing from some Python builds.
        password_hash = generate_password_hash("demo123", method="pbkdf2:sha256")
        user_id = conn.execute(
            "INSERT INTO users (name, email, password_hash) VALUES (?, ?, ?)",
            ("Demo User", "demo@spendly.com", password_hash),
        ).lastrowid

        # Amounts are in INR, listed oldest first.
        samples = [
            (1450.00, "Bills", "Electricity bill"),
            (250.00, "Food", "Lunch thali"),
            (180.00, "Transport", "Auto fare"),
            (620.00, "Health", "Pharmacy"),
            (2199.00, "Shopping", "Running shoes"),
            (500.00, "Entertainment", "Movie tickets"),
            (150.00, "Other", "Courier charges"),
            (840.00, "Food", "Weekly groceries"),
        ]

        # Spread the dates from the 1st of this month to today.
        today = date.today()
        expenses = []
        for i, (amount, category, description) in enumerate(samples):
            day = 1 + i * (today.day - 1) // (len(samples) - 1)
            expense_date = today.replace(day=day).isoformat()
            expenses.append((user_id, amount, category, expense_date, description))

        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            expenses,
        )
