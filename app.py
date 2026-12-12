import os
from datetime import date

from flask import Flask, flash, redirect, render_template, request, session, url_for
from werkzeug.security import check_password_hash

from database.db import create_user, get_db, get_user_by_email, init_db, seed_db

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


def placeholder_profile(name):
    """Return hard-coded profile data until real queries replace it.

    Amounts are INR. Transactions are newest first; categories are sorted by
    amount, largest first, and their pct values sum to 100.
    """
    return {
        "user": {
            "name": name,
            "email": "demo@spendly.com",
            "member_since": date(2026, 3, 14),
        },
        "stats": {
            "total_spent": 10000.00,
            "transaction_count": 8,
            "top_category": "Shopping",
        },
        "transactions": [
            {"date": date(2026, 12, 10), "description": "Weekly groceries", "category": "Food", "amount": 1850.00},
            {"date": date(2026, 12, 9), "description": "Movie tickets", "category": "Entertainment", "amount": 800.00},
            {"date": date(2026, 12, 7), "description": "Running shoes", "category": "Shopping", "amount": 2400.00},
            {"date": date(2026, 12, 5), "description": "Cab to airport", "category": "Transport", "amount": 1300.00},
            {"date": date(2026, 12, 4), "description": "Lunch thali", "category": "Food", "amount": 250.00},
            {"date": date(2026, 12, 3), "description": "Pharmacy", "category": "Health", "amount": 1200.00},
            {"date": date(2026, 12, 2), "description": "Courier charges", "category": "Other", "amount": 400.00},
            {"date": date(2026, 12, 1), "description": "Electricity bill", "category": "Bills", "amount": 1800.00},
        ],
        "categories": [
            {"name": "Shopping", "amount": 2400.00, "pct": 24},
            {"name": "Food", "amount": 2100.00, "pct": 21},
            {"name": "Bills", "amount": 1800.00, "pct": 18},
            {"name": "Transport", "amount": 1300.00, "pct": 13},
            {"name": "Health", "amount": 1200.00, "pct": 12},
            {"name": "Entertainment", "amount": 800.00, "pct": 8},
            {"name": "Other", "amount": 400.00, "pct": 4},
        ],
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
    return render_template("profile.html", **placeholder_profile(session.get("user_name", "")))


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
