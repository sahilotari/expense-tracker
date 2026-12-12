import os
from datetime import date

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
def load_recent_transactions(user_id):
    """Return up to 10 of the user's newest expenses as template-ready dicts."""
    return [
        {
            "date": date.fromisoformat(row["date"]),
            "description": row["description"],
            "category": row["category"],
            "amount": float(row["amount"]),
        }
        for row in get_recent_expenses(user_id)
    ]
# ==== END SECTION A ====


# ==== SECTION B: summary stats ====
def load_summary_stats(user_id):
    """Return total spent and transaction count for the profile stats cards."""
    row = get_expense_summary(user_id)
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


def load_category_breakdown(user_id):
    """Return per-category totals with whole percentages summing to 100."""
    rows = get_category_totals(user_id)
    cents = [round(float(row["amount"]) * 100) for row in rows]
    pcts = _whole_percentages(cents)
    return [
        {"name": row["category"], "amount": round(float(row["amount"]), 2), "pct": pct}
        for row, pct in zip(rows, pcts)
    ]
# ==== END SECTION C ====


def build_profile(user_id):
    """Return the profile page data for this user, or None if they no longer exist."""
    user = get_user_by_id(user_id)
    if user is None:
        return None

    categories = load_category_breakdown(user_id)
    stats = load_summary_stats(user_id)
    stats["top_category"] = categories[0]["name"] if categories else None

    return {
        "user": {
            "name": user["name"],
            "email": user["email"],
            # created_at is "YYYY-MM-DD HH:MM:SS"; keep the date part.
            "member_since": date.fromisoformat(user["created_at"][:10]),
        },
        "stats": stats,
        "transactions": load_recent_transactions(user_id),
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
    data = build_profile(session["user_id"])
    if data is None:
        # Stale session: the user row is gone.
        session.clear()
        return redirect(url_for("login"))
    return render_template("profile.html", **data)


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
