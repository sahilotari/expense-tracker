import os
import re
from calendar import monthrange
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from flask import (
    Flask,
    abort,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash

from database.db import (
    create_expense,
    create_user,
    delete_expense as db_delete_expense,
    get_category_totals,
    get_db,
    get_expense,
    get_expense_summary,
    get_recent_expenses,
    get_user_by_email,
    get_user_by_id,
    init_db,
    seed_db,
    update_expense,
)

app = Flask(__name__)
# The fallback is for local development only; set SECRET_KEY in production.
app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-only-insecure-secret-key")
# Explicit rather than relying on browser defaults: blocks most cross-site POSTs.
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
# The app only accepts small forms; reject oversized request bodies early (413).
app.config["MAX_CONTENT_LENGTH"] = 16 * 1024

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


def redirect_if_guest():
    """Send guests to the login page from signed-in-only pages; None if signed in."""
    if not session.get("user_id"):
        return redirect(url_for("login"))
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
            "id": row["id"],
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


# ==== SECTION E: add expense ====
# Must match the seed data and the profile-cat--* classes in profile.css.
CATEGORIES = [
    "Food",
    "Transport",
    "Bills",
    "Health",
    "Shopping",
    "Entertainment",
    "Other",
]
AMOUNT_MAX = Decimal("10000000")
DESCRIPTION_MAX = 200
_CENT = Decimal("0.01")
# Plain ASCII decimals only: no exponents, nan/inf, underscores or "+".
# "-" is allowed so a negative amount gets the "greater than 0" message.
_AMOUNT_RE = re.compile(r"-?([0-9]+(\.[0-9]*)?|\.[0-9]+)")
# date.fromisoformat() also accepts "20261215" and week dates on 3.11+.
_ISO_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def _parse_amount(raw):
    """Return (amount as a 2-dp Decimal, None) or (None, error message)."""
    raw = (raw or "").strip()
    if not raw:
        return None, "Enter an amount."
    if not _AMOUNT_RE.fullmatch(raw):
        return None, "Enter a valid amount."
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        # Unreachable once the regex matches; kept as a cheap safety net.
        return None, "Enter a valid amount."
    if amount <= 0:
        return None, "Enter an amount greater than 0."
    if amount > AMOUNT_MAX:
        return None, f"Amount must be ₹{AMOUNT_MAX:,} or less."
    if amount != amount.quantize(_CENT):
        return None, "Use at most 2 decimal places."
    return amount.quantize(_CENT), None


def _parse_expense_date(raw, today):
    """Return (date, None) or (None, error message). Future dates are rejected."""
    raw = (raw or "").strip()
    if not raw:
        return None, "Choose a date."
    if not _ISO_DATE_RE.fullmatch(raw):
        return None, "Enter a valid date."
    try:
        value = date.fromisoformat(raw)
    except ValueError:
        return None, "Enter a valid date."
    if value > today:
        return None, "Date can't be in the future."
    return value, None


def validate_expense(form, today):
    """Validate the expense form.

    Returns (cleaned, None), where cleaned holds the keyword arguments for
    create_expense(), or (None, error) with the first problem found.
    """
    amount, error = _parse_amount(form.get("amount"))
    if error:
        return None, error

    category = form.get("category", "")
    if category not in CATEGORIES:
        return None, "Choose a category."

    expense_date, error = _parse_expense_date(form.get("date"), today)
    if error:
        return None, error

    description = (form.get("description") or "").strip()
    if len(description) > DESCRIPTION_MAX:
        return None, f"Description must be {DESCRIPTION_MAX} characters or fewer."

    return {
        # Decimal is only for exact validation; the column is REAL, so store a float.
        "amount": float(amount),
        "category": category,
        "expense_date": expense_date.isoformat(),
        "description": description or None,
    }, None


def expense_form_values(row):
    """Turn a saved expense row into the form dict the expense form expects."""
    return {
        "amount": f"{float(row['amount']):.2f}",
        "category": row["category"],
        "date": row["date"],
        "description": row["description"] or "",
    }


def expense_details(row):
    """Turn a saved expense row into the dict the delete confirmation page shows."""
    return {
        "amount": float(row["amount"]),
        "category": row["category"],
        "date": date.fromisoformat(row["date"]),
        "description": row["description"],
    }
# ==== END SECTION E ====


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
    if response := redirect_if_guest():
        return response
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
    if response := redirect_if_guest():
        return response
    return render_template("analytics.html")


@app.route("/expenses/add", methods=["GET", "POST"])
def add_expense():
    if response := redirect_if_guest():
        return response
    today = date.today()
    form, error = {"date": today.isoformat()}, None

    if request.method == "POST":
        form = request.form
        cleaned, error = validate_expense(form, today)
        if error is None:
            if create_expense(session["user_id"], **cleaned) is None:
                # Stale session: the user row is gone.
                session.clear()
                return redirect(url_for("login"))
            flash("Expense added.")
            return redirect(url_for("profile"))

    return render_template(
        "add_expense.html",
        form=form,
        error=error,
        categories=CATEGORIES,
        today=today.isoformat(),
        amount_max=AMOUNT_MAX,
        description_max=DESCRIPTION_MAX,
    )


@app.route("/expenses/<int:id>/edit", methods=["GET", "POST"])
def edit_expense(id):
    if response := redirect_if_guest():
        return response
    user_id = session["user_id"]
    # Missing and other users' expenses look the same: 404, checked before validation.
    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)
    today = date.today()
    form, error = expense_form_values(expense), None

    if request.method == "POST":
        form = request.form
        cleaned, error = validate_expense(form, today)
        if error is None:
            if not update_expense(id, user_id, **cleaned):
                # Deleted between the lookup and the update.
                abort(404)
            flash("Expense updated.")
            return redirect(url_for("profile"))

    return render_template(
        "edit_expense.html",
        form=form,
        error=error,
        expense_id=id,
        categories=CATEGORIES,
        today=today.isoformat(),
        amount_max=AMOUNT_MAX,
        description_max=DESCRIPTION_MAX,
    )


@app.route("/expenses/<int:id>/delete", methods=["GET", "POST"])
def delete_expense(id):
    if response := redirect_if_guest():
        return response
    user_id = session["user_id"]
    # Missing and other users' expenses look the same: 404.
    expense = get_expense(id, user_id)
    if expense is None:
        abort(404)

    if request.method == "POST":
        if not db_delete_expense(id, user_id):
            # Already deleted between the lookup and now, e.g. in another tab.
            abort(404)
        flash("Expense deleted.")
        return redirect(url_for("profile"))

    # GET only asks for confirmation; it never changes data.
    return render_template(
        "delete_expense.html", expense=expense_details(expense), expense_id=id
    )


if __name__ == "__main__":
    app.run(debug=True, port=5001)
