import os
from calendar import monthrange
from datetime import date, timedelta

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import (
    create_user,
    get_category_totals,
    get_db,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
)

app = Flask(__name__)
# The fallback is for local development only; set SECRET_KEY in production.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-key")

with app.app_context():
    init_db()
    seed_db()


# ------------------------------------------------------------------ #
# Helpers                                                             #
# ------------------------------------------------------------------ #

def validate_registration(name, email, password):
    """Return an error message for invalid sign-up input, or None."""
    if not name or not email or not password:
        return "All fields are required."
    if len(password) < 8:
        return "Password must be at least 8 characters."
    return None


def redirect_if_signed_in():
    """Send signed-in users away from guest-only pages; None for guests."""
    if session.get("user_id"):
        return redirect(url_for("profile"))
    return None


def validate_login(email, password):
    """Return an error message for missing sign-in input, or None."""
    if not email or not password:
        return "All fields are required."
    return None


# ==== SECTION A: recent transactions ====
def load_recent_transactions(user_id, start=None, end=None):
    """Return up to 10 of the user's newest expenses in range as template-ready dicts."""
    return [
        {
            "date": date.fromisoformat(row["date"]),
            "description": row["description"],
            "category": row["category"],
            "amount": float(row["amount"]),
        }
        for row in get_recent_expenses(user_id, start=start, end=end)
    ]
# ==== END SECTION A ====


# ==== SECTION B: summary stats ====
def load_summary_stats(user_id, start=None, end=None):
    """Return total spent and transaction count for the profile stats cards."""
    row = get_expense_summary(user_id, start=start, end=end)
    return {
        "total_spent": round(float(row["total_spent"]), 2),
        "transaction_count": int(row["transaction_count"]),
    }
# ==== END SECTION B ====


# ==== SECTION C: category breakdown ====
def _whole_percentages(cents):
    """Split 100 across integer amounts (largest-remainder method)."""
    total = sum(cents)
    if total <= 0:
        return [0] * len(cents)
    parts = [divmod(c * 100, total) for c in cents]
    pcts = [floor for floor, _ in parts]
    leftover = 100 - sum(pcts)
    by_remainder = sorted(range(len(parts)), key=lambda i: parts[i][1], reverse=True)
    for i in by_remainder[:leftover]:
        pcts[i] += 1
    return pcts


def load_category_breakdown(user_id, start=None, end=None):
    """Return per-category totals with whole percentages summing to 100."""
    rows = get_category_totals(user_id, start=start, end=end)
    cents = [round(float(row["amount"]) * 100) for row in rows]
    pcts = _whole_percentages(cents)
    return [
        {"name": row["category"], "amount": round(float(row["amount"]), 2), "pct": pct}
        for row, pct in zip(rows, pcts)
    ]
# ==== END SECTION C ====


# ==== SECTION D: date filter ====
DATE_LABEL_FORMAT = "%d %b %Y"


def _iso_or_none(value):
    """Return a date as "YYYY-MM-DD", or None for None."""
    return value.isoformat() if value else None


def _months_ago(today, months):
    """Same day `months` calendar months earlier, clamped to that month's last day."""
    year, month0 = divmod(today.year * 12 + today.month - 1 - months, 12)
    month = month0 + 1
    return date(year, month, min(today.day, monthrange(year, month)[1]))


def date_presets(today):
    """Return the filter presets as dicts with key, label and ISO start/end (or None).

    Order matters: when two presets have the same bounds, the first one is active.
    """
    starts = [
        ("month", "This month", today.replace(day=1)),
        ("30d", "Last 30 days", today - timedelta(days=29)),
        ("3m", "Last 3 months", _months_ago(today, 3)),
        ("6m", "Last 6 months", _months_ago(today, 6)),
    ]
    today_iso = today.isoformat()
    return [
        {"key": "all", "label": "All time", "start": None, "end": None},
        *(
            {"key": key, "label": label, "start": start.isoformat(), "end": today_iso}
            for key, label, start in starts
        ),
    ]


def _parse_iso(value):
    """Return a date for an ISO date string, or None if it is blank or invalid."""
    value = (value or "").strip()
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError:
        return None


def _range_label(start, end):
    """Human-readable label for a custom range."""
    if start and end:
        return f"{start:{DATE_LABEL_FORMAT}} – {end:{DATE_LABEL_FORMAT}}"
    if start:
        return f"From {start:{DATE_LABEL_FORMAT}}"
    return f"Until {end:{DATE_LABEL_FORMAT}}"


def parse_date_range(args, presets):
    """Read ?start=&end= into the active period; invalid dates are ignored.

    `presets` is the list from date_presets(). Returns start/end (date or None)
    to filter by, start_value/end_value to refill the form, plus label, preset
    key (None for custom), error and filtered.
    """
    entered_start, entered_end = _parse_iso(args.get("start")), _parse_iso(args.get("end"))

    error = None
    start, end = entered_start, entered_end
    if start and end and start > end:
        error = "Start date must be on or before end date."
        start = end = None

    bounds = (_iso_or_none(start), _iso_or_none(end))
    # Presets are checked in order, so "This month" wins over "Last 30 days".
    preset = next((p for p in presets if (p["start"], p["end"]) == bounds), None)

    return {
        "start": start,
        "end": end,
        "start_value": _iso_or_none(entered_start) or "",
        "end_value": _iso_or_none(entered_end) or "",
        "error": error,
        "filtered": start is not None or end is not None,
        "preset": preset["key"] if preset else None,
        "label": preset["label"] if preset else _range_label(start, end),
    }
# ==== END SECTION D ====


def build_profile(user_id, start=None, end=None):
    """Return the profile page data for this user, or None if they no longer exist.

    start / end (dates or None) limit the expense figures; the user card is unfiltered.
    """
    user = get_user_by_id(user_id)
    if user is None:
        return None

    bounds = {"start": _iso_or_none(start), "end": _iso_or_none(end)}
    categories = load_category_breakdown(user_id, **bounds)
    stats = load_summary_stats(user_id, **bounds)
    stats["top_category"] = categories[0]["name"] if categories else None

    return {
        "user": {
            "name": user["name"],
            "email": user["email"],
            # created_at is "YYYY-MM-DD HH:MM:SS"; keep the date part.
            "member_since": date.fromisoformat(user["created_at"][:10]),
        },
        "stats": stats,
        "transactions": load_recent_transactions(user_id, **bounds),
        "categories": categories,
    }


@app.template_filter("initials")
def initials(name):
    """'Demo User' -> 'DU'; 'Sahil' -> 'S'; blank -> '?'."""
    parts = (name or "").split()
    if not parts:
        return "?"
    letters = parts[0][0] + (parts[-1][0] if len(parts) > 1 else "")
    return letters.upper()


# ------------------------------------------------------------------ #
# Routes                                                              #
# ------------------------------------------------------------------ #

@app.route("/")
def landing():
    return render_template("landing.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if response := redirect_if_signed_in():
        return response
    if request.method == "GET":
        return render_template("register.html")

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_registration(name, email, password)
    if error is None and create_user(name, email, password) is None:
        error = "An account with that email already exists."

    if error:
        return render_template("register.html", error=error, name=name, email=email)

    flash("Account created. Please sign in.")
    return redirect(url_for("login"))


@app.route("/login", methods=["GET", "POST"])
def login():
    if response := redirect_if_signed_in():
        return response
    if request.method == "GET":
        return render_template("login.html")

    email = request.form.get("email", "").strip().lower()
    password = request.form.get("password", "")

    error = validate_login(email, password)
    user = None
    if error is None:
        user = get_user_by_email(email)
        if user is None or not check_password_hash(user["password_hash"], password):
            error = "Invalid email or password."

    if error:
        return render_template("login.html", error=error, email=email)

    session.clear()
    session["user_id"] = user["id"]
    session["user_name"] = user["name"]
    return redirect(url_for("profile"))


@app.route("/logout")
def logout():
    # Clear first: flashed messages are stored in the session.
    session.clear()
    flash("You have been signed out.")
    return redirect(url_for("login"))


@app.route("/terms")
def terms():
    return render_template("terms.html")


@app.route("/privacy")
def privacy():
    return render_template("privacy.html")


@app.route("/profile")
def profile():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    presets = date_presets(date.today())
    period = parse_date_range(request.args, presets)
    data = build_profile(session["user_id"], period["start"], period["end"])
    if data is None:
        # Stale session: the user row is gone.
        session.clear()
        return redirect(url_for("login"))
    return render_template(
        "profile.html", **data, period=period, presets=presets
    )


@app.route("/analytics")
def analytics():
    if not session.get("user_id"):
        return redirect(url_for("login"))
    return render_template("analytics.html")


# ------------------------------------------------------------------ #
# Placeholder routes — students will implement these                  #
# ------------------------------------------------------------------ #


@app.route("/expenses/add")
def add_expense():
    return "Add expense — coming in Step 7"


@app.route("/expenses/<int:id>/edit")
def edit_expense(id):
    return "Edit expense — coming in Step 8"


@app.route("/expenses/<int:id>/delete")
def delete_expense(id):
    return "Delete expense — coming in Step 9"


if __name__ == "__main__":
    app.run(debug=True, port=5001)
