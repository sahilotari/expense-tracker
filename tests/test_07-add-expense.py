"""Tests for Step 07: add expense (GET/POST /expenses/add).

Written from the spec (.claude/specs/07-add-expense.md), not from the
implementation. Every test runs against a throwaway SQLite file; the real
``expense_tracker.db`` is never touched.

Run with:  pytest tests/test_07-add-expense.py -v
"""
import re
import sqlite3
import sys
from contextlib import closing
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

import pytest
from flask import url_for

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import database.db as dbmod  # noqa: E402  (importing it has no side effects)

CATEGORIES = ["Food", "Transport", "Bills", "Health", "Shopping", "Entertainment", "Other"]
FLASH_MSG = "Expense added."
DEMO_EMAIL, DEMO_PASSWORD = "demo@spendly.com", "demo123"
DEMO_DESCRIPTIONS = [
    "Electricity bill", "Lunch thali", "Auto fare", "Pharmacy",
    "Running shoes", "Movie tickets", "Courier charges", "Weekly groceries",
]


# --------------------------------------------------------------------------- #
# Fixtures                                                                    #
# --------------------------------------------------------------------------- #

@pytest.fixture(scope="session")
def app_module(tmp_path_factory):
    """Import ``app`` once, with DB_PATH pointed at a temp file.

    ``app.py`` runs init_db() and seed_db() at import time, so DB_PATH must be
    re-pointed before the import to keep the real database untouched.
    """
    original = dbmod.DB_PATH
    dbmod.DB_PATH = tmp_path_factory.mktemp("import_db") / "import.db"
    try:
        import app as module
    finally:
        dbmod.DB_PATH = original
    return module


@pytest.fixture
def flask_app(app_module, tmp_path, monkeypatch):
    """The Flask app bound to a fresh, empty (unseeded) per-test database."""
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "test.db")
    dbmod.init_db()
    app_module.app.config.update(TESTING=True)
    return app_module.app


@pytest.fixture
def client(flask_app):
    return flask_app.test_client()


@pytest.fixture
def alice_id(flask_app):
    return add_user("Alice Anderson", "alice@example.com")


@pytest.fixture
def bob_id(flask_app):
    return add_user("Bob Brown", "bob@example.com")


@pytest.fixture
def alice(flask_app, client, alice_id):
    """Test client signed in as Alice (who has no expenses)."""
    return login(flask_app, client, "alice@example.com")


@pytest.fixture
def demo(flask_app, client):
    """Test client signed in as the seeded demo user (8 seeded expenses)."""
    dbmod.seed_db()
    return login(flask_app, client, DEMO_EMAIL, DEMO_PASSWORD)


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #

def route(flask_app, endpoint, **values):
    with flask_app.test_request_context():
        return url_for(endpoint, **values)


def add_user(name, email, password="password123"):
    user_id = dbmod.create_user(name, email, password)
    assert user_id is not None, f"could not create test user {email}"
    return user_id


def login(flask_app, client, email, password="password123"):
    resp = client.post(
        route(flask_app, "login"), data={"email": email, "password": password}
    )
    assert resp.status_code == 302, f"login for {email} should redirect"
    return client


def fetch_all(sql, params=()):
    with closing(dbmod.get_db()) as conn:
        return [tuple(r) for r in conn.execute(sql, params).fetchall()]


def count_expenses(user_id=None):
    if user_id is None:
        return fetch_all("SELECT COUNT(*) FROM expenses")[0][0]
    return fetch_all("SELECT COUNT(*) FROM expenses WHERE user_id = ?", (user_id,))[0][0]


def rows_for(user_id):
    """(user_id, amount, category, date, description) rows, oldest first."""
    return fetch_all(
        "SELECT user_id, amount, category, date, description FROM expenses "
        "WHERE user_id = ? ORDER BY id",
        (user_id,),
    )


def inr(value):
    return f"₹{value:,.2f}"


def valid_form(**overrides):
    """A valid submission; pass ``key=None`` to leave a field out entirely."""
    data = {
        "amount": "349.50",
        "category": "Food",
        "date": date.today().isoformat(),
        "description": "Dinner",
    }
    data.update(overrides)
    return {k: v for k, v in data.items() if v is not None}


def post_expense(client, flask_app, follow_redirects=False, **overrides):
    return client.post(
        route(flask_app, "add_expense"),
        data=valid_form(**overrides),
        follow_redirects=follow_redirects,
    )


class Page(HTMLParser):
    """Minimal structural view of a rendered page (form fields, stats, links)."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.html = html
        self.texts = []        # non-blank text nodes, stripped, in order
        self.anchors = []      # {"attrs": {...}, "text": str}
        self.forms = []        # {"attrs": {...}}
        self.inputs = []       # attrs of every <input>
        self.labels = []       # attrs of every <label>
        self.buttons = []      # {"attrs": {...}, "text": str}
        self.selects = []      # {"attrs": {...}, "options": [{"value","text","selected"}]}
        self.errors = []       # text of every alert / "error" element
        self._anchor = None
        self._button = None
        self._select = None
        self._option = None
        self._err = None       # [tag, depth, text]
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = (attrs.get("class") or "").lower()
        if self._err is not None:
            if tag == self._err[0]:
                self._err[1] += 1
        elif attrs.get("role") == "alert" or "error" in classes:
            self._err = [tag, 1, ""]
        if tag == "a":
            self._anchor = {"attrs": attrs, "text": ""}
        elif tag == "form":
            self.forms.append({"attrs": attrs})
        elif tag == "input":
            self.inputs.append(attrs)
        elif tag == "label":
            self.labels.append(attrs)
        elif tag == "button":
            self._button = {"attrs": attrs, "text": ""}
        elif tag == "select":
            self._select = {"attrs": attrs, "options": []}
            self.selects.append(self._select)
        elif tag == "option" and self._select is not None:
            self._option = {"attrs": attrs, "text": ""}

    def handle_endtag(self, tag):
        if self._err is not None and tag == self._err[0]:
            self._err[1] -= 1
            if self._err[1] == 0:
                self.errors.append(" ".join(self._err[2].split()))
                self._err = None
        if tag == "a" and self._anchor is not None:
            self._anchor["text"] = " ".join(self._anchor["text"].split())
            self.anchors.append(self._anchor)
            self._anchor = None
        elif tag == "button" and self._button is not None:
            self._button["text"] = " ".join(self._button["text"].split())
            self.buttons.append(self._button)
            self._button = None
        elif tag == "option" and self._option is not None:
            text = " ".join(self._option["text"].split())
            self._select["options"].append({
                "value": self._option["attrs"].get("value", text),
                "text": text,
                "selected": "selected" in self._option["attrs"],
            })
            self._option = None
        elif tag == "select":
            self._select = None

    def handle_data(self, data):
        if self._err is not None:
            self._err[2] += data
        if self._anchor is not None:
            self._anchor["text"] += data
        if self._button is not None:
            self._button["text"] += data
        if self._option is not None:
            self._option["text"] += data
        if data.strip():
            self.texts.append(" ".join(data.split()))

    # ---- add-expense form ----
    def input(self, name):
        for i in self.inputs:
            if i.get("name") == name:
                return i
        raise AssertionError(f"no <input name={name!r}> on the page")

    def select(self, name):
        for s in self.selects:
            if s["attrs"].get("name") == name:
                return s
        raise AssertionError(f"no <select name={name!r}> on the page")

    def category_options(self):
        return [o["value"] for o in self.select("category")["options"] if o["value"]]

    def selected_category(self):
        chosen = [o["value"] for o in self.select("category")["options"]
                  if o["selected"] and o["value"]]
        return chosen[0] if chosen else None

    def values(self):
        return {
            "amount": self.input("amount").get("value", ""),
            "category": self.selected_category(),
            "date": self.input("date").get("value", ""),
            "description": self.input("description").get("value", ""),
        }

    # ---- profile page ----
    def _after(self, label, offset=1):
        assert label in self.texts, f"expected a {label!r} stat label on the page"
        return self.texts[self.texts.index(label) + offset]

    @property
    def total(self):
        return self._after("Total spent")

    @property
    def count(self):
        return int(self._after("Transactions"))

    @property
    def top_category(self):
        return self._after("Top category")

    @property
    def percentages(self):
        return [int(t[:-1]) for t in self.texts if re.fullmatch(r"\d+%", t)]


def get_page(client, flask_app, endpoint, **params):
    resp = client.get(route(flask_app, endpoint), query_string=params)
    assert resp.status_code == 200, f"{endpoint} returned {resp.status_code}"
    return Page(resp.get_data(as_text=True))


def assert_rejected(resp, page_rows_before, user_id):
    """The form was re-rendered (not redirected), with one inline error and no new row."""
    assert resp.status_code in (200, 400), (
        f"validation failure should re-render the form, got {resp.status_code}"
    )
    page = Page(resp.get_data(as_text=True))
    assert len(page.errors) == 1, f"expected exactly one inline error, got {page.errors}"
    assert page.errors[0], "the inline error message must not be empty"
    assert page.category_options() == CATEGORIES, "the form must still be rendered"
    assert rows_for(user_id) == page_rows_before, "no row may be inserted on a validation error"
    return page


# --------------------------------------------------------------------------- #
# Auth guard                                                                  #
# --------------------------------------------------------------------------- #

class TestAuthGuard:
    def test_get_signed_out_redirects_to_login(self, flask_app, client):
        resp = client.get(route(flask_app, "add_expense"))
        assert resp.status_code == 302, "guests must be redirected"
        assert urlparse(resp.headers["Location"]).path == route(flask_app, "login")

    def test_post_signed_out_redirects_to_login(self, flask_app, client):
        resp = post_expense(client, flask_app)
        assert resp.status_code == 302, "guests must be redirected"
        assert urlparse(resp.headers["Location"]).path == route(flask_app, "login")

    def test_post_signed_out_inserts_no_row(self, flask_app, client, alice_id):
        post_expense(client, flask_app)
        assert count_expenses() == 0, "a guest POST must not create an expense"

    def test_post_signed_out_with_forged_user_id_inserts_no_row(self, flask_app, client, alice_id):
        post_expense(client, flask_app, user_id=str(alice_id))
        assert count_expenses() == 0

    def test_signed_out_get_does_not_render_the_form(self, flask_app, client):
        resp = client.get(route(flask_app, "add_expense"))
        assert 'name="amount"' not in resp.get_data(as_text=True)

    def test_logout_then_add_expense_redirects_to_login(self, flask_app, alice):
        alice.get(route(flask_app, "logout"))
        resp = alice.get(route(flask_app, "add_expense"))
        assert resp.status_code == 302
        assert urlparse(resp.headers["Location"]).path == route(flask_app, "login")


# --------------------------------------------------------------------------- #
# GET: the form                                                               #
# --------------------------------------------------------------------------- #

class TestFormRendering:
    def test_get_signed_in_returns_200_with_heading(self, flask_app, alice):
        resp = alice.get(route(flask_app, "add_expense"))
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Add expense" in body, "expected the 'Add expense' heading"

    def test_page_extends_base_layout(self, flask_app, alice):
        body = alice.get(route(flask_app, "add_expense")).get_data(as_text=True)
        assert "<html" in body and "</html>" in body
        assert "Spendly" in body, "base layout branding expected"
        assert body.count("<nav") >= 1, "base layout navigation expected"

    def test_page_loads_expense_form_stylesheet(self, flask_app, alice):
        body = alice.get(route(flask_app, "add_expense")).get_data(as_text=True)
        assert "css/expense-form.css" in body

    def test_form_posts_to_add_expense_endpoint(self, flask_app, alice):
        page = get_page(alice, flask_app, "add_expense")
        forms = [f for f in page.forms if (f["attrs"].get("method") or "").lower() == "post"]
        assert forms, "expected a POST form"
        assert urlparse(forms[0]["attrs"]["action"]).path == route(flask_app, "add_expense")

    def test_category_dropdown_lists_exactly_the_seven_categories(self, flask_app, alice):
        page = get_page(alice, flask_app, "add_expense")
        assert page.category_options() == CATEGORIES
        # HTMLParser maps a valueless boolean attribute to None, so test membership.
        assert "required" in page.select("category")["attrs"]

    def test_date_defaults_to_today_and_max_is_today(self, flask_app, alice):
        today = date.today().isoformat()
        page = get_page(alice, flask_app, "add_expense")
        date_input = page.input("date")
        assert date_input.get("type") == "date"
        assert date_input.get("value") == today
        assert date_input.get("max") == today
        assert "required" in date_input

    def test_amount_input_attributes(self, flask_app, alice):
        amount = get_page(alice, flask_app, "add_expense").input("amount")
        assert amount.get("type") == "number"
        assert amount.get("step") == "0.01"
        assert amount.get("min") == "0.01"
        assert "required" in amount

    def test_description_input_is_optional_with_maxlength_200(self, flask_app, alice):
        description = get_page(alice, flask_app, "add_expense").input("description")
        assert description.get("type") == "text"
        assert description.get("maxlength") == "200"
        assert "required" not in description

    def test_fresh_form_has_no_amount_description_or_category_preselected(self, flask_app, alice):
        values = get_page(alice, flask_app, "add_expense").values()
        assert values["amount"] == ""
        assert values["description"] == ""
        assert values["category"] is None

    def test_every_input_has_a_visible_label(self, flask_app, alice):
        page = get_page(alice, flask_app, "add_expense")
        label_targets = {l.get("for") for l in page.labels}
        fields = [page.input("amount"), page.input("date"),
                  page.input("description"), page.select("category")["attrs"]]
        for attrs in fields:
            assert attrs.get("id"), f"{attrs.get('name')} needs an id for its label"
            assert attrs["id"] in label_targets, f"{attrs.get('name')} has no <label for=...>"

    def test_form_has_rupee_prefix(self, flask_app, alice):
        body = alice.get(route(flask_app, "add_expense")).get_data(as_text=True)
        assert "₹" in body

    def test_form_has_primary_button_and_cancel_link_to_profile(self, flask_app, alice):
        page = get_page(alice, flask_app, "add_expense")
        assert any(b["text"] == "Add expense" for b in page.buttons), "expected an 'Add expense' button"
        cancel = [a for a in page.anchors if a["text"] == "Cancel"]
        assert cancel, "expected a Cancel link"
        assert urlparse(cancel[0]["attrs"]["href"]).path == route(flask_app, "profile")

    def test_get_shows_no_error(self, flask_app, alice):
        assert get_page(alice, flask_app, "add_expense").errors == []

    def test_get_does_not_insert_anything(self, flask_app, alice, alice_id):
        get_page(alice, flask_app, "add_expense")
        assert count_expenses() == 0

    def test_demo_user_sees_the_form(self, flask_app, demo):
        page = get_page(demo, flask_app, "add_expense")
        assert page.category_options() == CATEGORIES
        assert page.input("date").get("value") == date.today().isoformat()

    def test_today_is_computed_per_request_not_at_import(self, flask_app, app_module, alice, monkeypatch):
        if not hasattr(app_module, "date"):
            pytest.skip("app module does not expose `date`; cannot freeze today")
        frozen = date(2024, 6, 15)

        class FrozenDate(date):
            @classmethod
            def today(cls):
                return frozen

        monkeypatch.setattr(app_module, "date", FrozenDate)
        page = get_page(alice, flask_app, "add_expense")
        assert page.input("date").get("value") == "2024-06-15"
        assert page.input("date").get("max") == "2024-06-15"

    def test_frozen_today_governs_future_date_check(self, flask_app, app_module, alice, alice_id, monkeypatch):
        if not hasattr(app_module, "date"):
            pytest.skip("app module does not expose `date`; cannot freeze today")
        frozen = date(2024, 6, 15)

        class FrozenDate(date):
            @classmethod
            def today(cls):
                return frozen

        monkeypatch.setattr(app_module, "date", FrozenDate)
        resp = post_expense(alice, flask_app, date="2024-06-16")
        assert resp.status_code in (200, 400), "the day after 'today' must be rejected"
        assert count_expenses() == 0
        resp = post_expense(alice, flask_app, date="2024-06-15")
        assert resp.status_code == 302, "'today' itself must be accepted"
        assert count_expenses() == 1


# --------------------------------------------------------------------------- #
# POST: happy path                                                            #
# --------------------------------------------------------------------------- #

class TestAddExpenseSuccess:
    def test_valid_post_redirects_to_profile(self, flask_app, alice):
        resp = post_expense(alice, flask_app)
        assert resp.status_code == 302, "success must redirect (Post/Redirect/Get)"
        assert urlparse(resp.headers["Location"]).path == route(flask_app, "profile")

    def test_valid_post_does_not_render_the_form_directly(self, flask_app, alice):
        resp = post_expense(alice, flask_app)
        assert 'name="amount"' not in resp.get_data(as_text=True)

    def test_valid_post_inserts_row_for_session_user(self, flask_app, alice, alice_id):
        today = date.today().isoformat()
        post_expense(alice, flask_app)
        assert rows_for(alice_id) == [(alice_id, 349.50, "Food", today, "Dinner")]

    def test_flash_message_shown_on_profile_after_redirect(self, flask_app, alice):
        resp = post_expense(alice, flask_app, follow_redirects=True)
        assert resp.status_code == 200
        assert FLASH_MSG in resp.get_data(as_text=True), "expected the success flash message"

    def test_flash_message_not_repeated_on_next_profile_visit(self, flask_app, alice):
        post_expense(alice, flask_app, follow_redirects=True)
        page = get_page(alice, flask_app, "profile")
        assert FLASH_MSG not in page.html, "flash messages are shown once"

    def test_refreshing_profile_after_add_does_not_resubmit(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, follow_redirects=True)
        get_page(alice, flask_app, "profile")
        get_page(alice, flask_app, "profile")
        assert count_expenses(alice_id) == 1, "reloading the page must not add another expense"

    def test_two_submissions_create_two_rows(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, description="one")
        post_expense(alice, flask_app, description="two")
        assert [r[4] for r in rows_for(alice_id)] == ["one", "two"]

    @pytest.mark.parametrize("category", CATEGORIES)
    def test_every_category_is_accepted(self, flask_app, alice, alice_id, category):
        resp = post_expense(alice, flask_app, category=category)
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][2] == category

    @pytest.mark.parametrize(
        "raw, stored",
        [
            ("349.50", 349.50),
            ("349.5", 349.5),
            ("100", 100.0),
            ("0.01", 0.01),
            ("0.1", 0.1),
            ("12.30", 12.3),
            ("1234.56", 1234.56),
            ("10000000", 10000000.0),
            ("10000000.00", 10000000.0),
        ],
    )
    def test_valid_amounts_are_stored_to_two_decimals(
        self, flask_app, alice, alice_id, raw, stored
    ):
        resp = post_expense(alice, flask_app, amount=raw)
        assert resp.status_code == 302, f"{raw!r} should be accepted"
        (row,) = rows_for(alice_id)
        assert row[1] == pytest.approx(stored, abs=1e-9)
        assert round(row[1], 2) == row[1], "amount must be stored rounded to 2 dp"

    def test_past_date_is_accepted_and_stored_as_iso_string(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, date="2025-03-05")
        assert rows_for(alice_id)[0][3] == "2025-03-05"

    def test_today_is_accepted(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, date=date.today().isoformat())
        assert rows_for(alice_id)[0][3] == date.today().isoformat()

    def test_leap_day_is_accepted(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, date="2024-02-29")
        assert rows_for(alice_id)[0][3] == "2024-02-29"

    def test_very_old_date_is_accepted(self, flask_app, alice, alice_id):
        assert post_expense(alice, flask_app, date="2000-01-01").status_code == 302
        assert rows_for(alice_id)[0][3] == "2000-01-01"

    @pytest.mark.parametrize(
        "text",
        ["Chai ☕ चाय", "O'Brien & Sons", "100% cash", "a,b;c", "Dinner"],
    )
    def test_descriptions_are_stored_verbatim(self, flask_app, alice, alice_id, text):
        post_expense(alice, flask_app, description=text)
        assert rows_for(alice_id)[0][4] == text

    def test_description_is_stripped_of_surrounding_whitespace(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, description="   Dinner out \t ")
        assert rows_for(alice_id)[0][4] == "Dinner out"

    def test_description_of_exactly_200_characters_is_accepted(self, flask_app, alice, alice_id):
        text = "x" * 200
        resp = post_expense(alice, flask_app, description=text)
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][4] == text

    def test_200_characters_plus_padding_is_accepted_after_stripping(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, description="  " + "y" * 200 + "  ")
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][4] == "y" * 200

    @pytest.mark.parametrize("blank", ["", " ", "   \t  "])
    def test_blank_description_is_stored_as_null(self, flask_app, alice, alice_id, blank):
        resp = post_expense(alice, flask_app, description=blank)
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][4] is None, "blank description must be NULL, not ''"

    def test_missing_description_field_is_stored_as_null(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, description=None)
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][4] is None

    def test_null_description_check_in_raw_sqlite(self, flask_app, alice, alice_id):
        post_expense(alice, flask_app, description="")
        assert fetch_all(
            "SELECT COUNT(*) FROM expenses WHERE user_id = ? AND description IS NULL",
            (alice_id,),
        )[0][0] == 1

    def test_sql_injection_in_description_is_stored_as_plain_text(self, flask_app, alice, alice_id):
        evil = "x'); DROP TABLE expenses; --"
        resp = post_expense(alice, flask_app, description=evil)
        assert resp.status_code == 302
        assert rows_for(alice_id)[0][4] == evil
        assert count_expenses() == 1, "expenses table must be intact"

    def test_markup_in_description_is_escaped_on_profile(self, flask_app, alice):
        post_expense(alice, flask_app, description="<script>alert(1)</script>")
        page = get_page(alice, flask_app, "profile")
        assert "<script>alert(1)</script>" not in page.html


# --------------------------------------------------------------------------- #
# POST: user identity and isolation                                           #
# --------------------------------------------------------------------------- #

class TestOwnership:
    def test_user_id_in_form_is_ignored(self, flask_app, alice, alice_id, bob_id):
        resp = post_expense(alice, flask_app, user_id=str(bob_id))
        assert resp.status_code == 302
        assert count_expenses(alice_id) == 1
        assert count_expenses(bob_id) == 0, "user_id must come from the session only"

    @pytest.mark.parametrize("forged", ["999", "abc", "", "0", "-1"])
    def test_garbage_user_id_in_form_is_harmless(self, flask_app, alice, alice_id, forged):
        resp = post_expense(alice, flask_app, user_id=forged)
        assert resp.status_code == 302
        assert count_expenses(alice_id) == 1
        assert count_expenses() == 1

    def test_user_id_in_query_string_is_ignored(self, flask_app, alice, alice_id, bob_id):
        alice.post(
            route(flask_app, "add_expense") + f"?user_id={bob_id}",
            data=valid_form(),
        )
        assert count_expenses(alice_id) == 1
        assert count_expenses(bob_id) == 0

    def test_new_expense_belongs_to_the_user_who_posted_it(self, flask_app, alice, alice_id, bob_id):
        bob = login(flask_app, flask_app.test_client(), "bob@example.com")
        post_expense(alice, flask_app, description="alice only")
        post_expense(bob, flask_app, description="bob only")
        assert [r[4] for r in rows_for(alice_id)] == ["alice only"]
        assert [r[4] for r in rows_for(bob_id)] == ["bob only"]

    def test_other_users_profile_does_not_show_new_expense(self, flask_app, alice, alice_id, bob_id):
        post_expense(alice, flask_app, description="ALICE-PRIVATE", amount="777.00")
        bob = login(flask_app, flask_app.test_client(), "bob@example.com")
        page = get_page(bob, flask_app, "profile")
        assert "ALICE-PRIVATE" not in page.html
        assert inr(777.00) not in page.html
        assert page.count == 0
        assert page.total == inr(0)

    def test_demo_expense_does_not_leak_to_second_user(self, flask_app, demo, bob_id):
        post_expense(demo, flask_app, description="DEMO-PRIVATE")
        bob = login(flask_app, flask_app.test_client(), "bob@example.com")
        page = get_page(bob, flask_app, "profile")
        assert "DEMO-PRIVATE" not in page.html
        assert page.count == 0

    def test_valid_post_does_not_change_other_users_rows(self, flask_app, demo, alice_id):
        demo_id = dbmod.get_user_by_email(DEMO_EMAIL)["id"]
        before = rows_for(demo_id)
        alice_client = login(flask_app, flask_app.test_client(), "alice@example.com")
        post_expense(alice_client, flask_app)
        assert rows_for(demo_id) == before


# --------------------------------------------------------------------------- #
# POST: validation errors                                                     #
# --------------------------------------------------------------------------- #

class TestAmountValidation:
    @pytest.mark.parametrize(
        "bad",
        [
            "", "   ", "0", "0.0", "0.00", "-5", "-0.01", "abc", "12.345", "1.001",
            "nan", "NaN", "inf", "-inf", "Infinity", "10000000.01", "10000001",
            "99999999999", "1 2", "₹50", "--5", "0x10",
        ],
    )
    def test_invalid_amount_is_rejected_with_inline_error(
        self, flask_app, alice, alice_id, bad
    ):
        resp = post_expense(alice, flask_app, amount=bad)
        assert_rejected(resp, [], alice_id)

    def test_missing_amount_field_is_rejected(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, amount=None)
        assert_rejected(resp, [], alice_id)

    @pytest.mark.parametrize("bad", ["0", "0.00", "-5", "-0.01"])
    def test_non_positive_amount_error_says_greater_than_zero(self, flask_app, alice, alice_id, bad):
        resp = post_expense(alice, flask_app, amount=bad)
        page = assert_rejected(resp, [], alice_id)
        assert "greater than 0" in page.errors[0], (
            f"expected the 'Enter an amount greater than 0.' style message, got {page.errors[0]!r}"
        )

    def test_failed_amount_keeps_other_entered_values(self, flask_app, alice, alice_id):
        resp = post_expense(
            alice, flask_app, amount="12.345", category="Health",
            date="2025-02-02", description="Pharmacy run",
        )
        page = assert_rejected(resp, [], alice_id)
        assert page.values() == {
            "amount": "12.345",
            "category": "Health",
            "date": "2025-02-02",
            "description": "Pharmacy run",
        }

    def test_failed_amount_keeps_entered_text_even_if_not_a_number(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, amount="abc", description="kept")
        page = assert_rejected(resp, [], alice_id)
        assert page.input("amount").get("value") == "abc"
        assert page.input("description").get("value") == "kept"

    def test_boundary_just_below_limit_is_accepted_and_just_above_rejected(
        self, flask_app, alice, alice_id
    ):
        assert post_expense(alice, flask_app, amount="9999999.99").status_code == 302
        before = rows_for(alice_id)
        assert_rejected(post_expense(alice, flask_app, amount="10000000.01"), before, alice_id)


class TestCategoryValidation:
    @pytest.mark.parametrize(
        "bad",
        ["", " ", "food", "FOOD", "Groceries", "Food ", " Food", "Food,Other", "Rent", "0", "<b>Food</b>"],
    )
    def test_category_not_in_list_is_rejected(self, flask_app, alice, alice_id, bad):
        resp = post_expense(alice, flask_app, category=bad)
        assert_rejected(resp, [], alice_id)

    def test_missing_category_field_is_rejected(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, category=None)
        assert_rejected(resp, [], alice_id)

    def test_failed_category_keeps_other_entered_values(self, flask_app, alice, alice_id):
        resp = post_expense(
            alice, flask_app, category="Groceries", amount="42.50",
            date="2025-02-02", description="Veg",
        )
        page = assert_rejected(resp, [], alice_id)
        values = page.values()
        assert values["amount"] == "42.50"
        assert values["date"] == "2025-02-02"
        assert values["description"] == "Veg"
        assert values["category"] is None, "an invalid category must not be preselected"


class TestDateValidation:
    @staticmethod
    def _future(days):
        return (date.today() + timedelta(days=days)).isoformat()

    @pytest.mark.parametrize(
        "bad",
        [
            "", "   ", "garbage", "2025-02-30", "2025-13-01", "2025-00-10",
            "15/03/2025", "03-15-2025", "2025/03/15", "2025-3-5", "20250315",
            "2025-03-15T10:00", "0000-01-01", "<script>",
        ],
    )
    def test_invalid_date_is_rejected_with_inline_error(self, flask_app, alice, alice_id, bad):
        resp = post_expense(alice, flask_app, date=bad)
        assert_rejected(resp, [], alice_id)

    def test_missing_date_field_is_rejected(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, date=None)
        assert_rejected(resp, [], alice_id)

    @pytest.mark.parametrize("days", [1, 2, 30, 365, 36500])
    def test_future_date_is_rejected(self, flask_app, alice, alice_id, days):
        resp = post_expense(alice, flask_app, date=self._future(days))
        assert_rejected(resp, [], alice_id)

    def test_far_future_year_is_rejected(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, date="9999-12-31")
        assert_rejected(resp, [], alice_id)

    def test_yesterday_is_accepted_but_tomorrow_is_not(self, flask_app, alice, alice_id):
        assert post_expense(alice, flask_app, date=self._future(-1)).status_code == 302
        before = rows_for(alice_id)
        assert_rejected(post_expense(alice, flask_app, date=self._future(1)), before, alice_id)

    def test_failed_date_keeps_entered_values(self, flask_app, alice, alice_id):
        bad = self._future(10)
        resp = post_expense(
            alice, flask_app, date=bad, amount="88.80", category="Bills", description="Rent-ish",
        )
        page = assert_rejected(resp, [], alice_id)
        assert page.values() == {
            "amount": "88.80", "category": "Bills", "date": bad, "description": "Rent-ish",
        }


class TestDescriptionValidation:
    @pytest.mark.parametrize("length", [201, 250, 1000, 5000])
    def test_description_longer_than_200_is_rejected(self, flask_app, alice, alice_id, length):
        resp = post_expense(alice, flask_app, description="d" * length)
        assert_rejected(resp, [], alice_id)

    def test_failed_description_keeps_entered_values(self, flask_app, alice, alice_id):
        long_text = "z" * 201
        resp = post_expense(
            alice, flask_app, description=long_text, amount="19.99",
            category="Transport", date="2025-04-04",
        )
        page = assert_rejected(resp, [], alice_id)
        assert page.values() == {
            "amount": "19.99", "category": "Transport",
            "date": "2025-04-04", "description": long_text,
        }

    def test_multibyte_characters_are_counted_as_characters(self, flask_app, alice, alice_id):
        assert post_expense(alice, flask_app, description="₹" * 200).status_code == 302
        before = rows_for(alice_id)
        assert_rejected(post_expense(alice, flask_app, description="₹" * 201), before, alice_id)


class TestErrorPresentation:
    def test_error_is_shown_above_the_form(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, amount="0")
        html = resp.get_data(as_text=True)
        page = Page(html)
        assert page.errors, "expected an inline error"
        assert html.index(page.errors[0]) < html.index("<form"), (
            "the error message must appear above the form"
        )

    def test_only_the_first_error_is_shown_when_everything_is_wrong(self, flask_app, alice, alice_id):
        resp = alice.post(
            route(flask_app, "add_expense"),
            data={"amount": "abc", "category": "Nope", "date": "garbage", "description": "q" * 300},
        )
        page = assert_rejected(resp, [], alice_id)
        assert len(page.errors) == 1

    def test_empty_post_body_is_rejected_without_server_error(self, flask_app, alice, alice_id):
        resp = alice.post(route(flask_app, "add_expense"), data={})
        assert_rejected(resp, [], alice_id)

    def test_rejected_post_does_not_flash_success(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, amount="-5")
        assert FLASH_MSG not in resp.get_data(as_text=True)
        page = get_page(alice, flask_app, "profile")
        assert FLASH_MSG not in page.html

    def test_error_page_keeps_date_max_and_categories(self, flask_app, alice, alice_id):
        resp = post_expense(alice, flask_app, amount="0")
        page = Page(resp.get_data(as_text=True))
        assert page.category_options() == CATEGORIES
        assert page.input("date").get("max") == date.today().isoformat()

    def test_user_input_is_escaped_when_form_is_re_rendered(self, flask_app, alice, alice_id):
        payload = '"><script>alert(1)</script>'
        resp = post_expense(alice, flask_app, amount=payload, description=payload)
        body = resp.get_data(as_text=True)
        assert "<script>alert(1)</script>" not in body, "echoed values must be HTML-escaped"
        assert count_expenses() == 0

    def test_rejected_post_is_also_checked_for_other_users_rows(self, flask_app, demo):
        demo_id = dbmod.get_user_by_email(DEMO_EMAIL)["id"]
        before = count_expenses()
        post_expense(demo, flask_app, amount="0")
        assert count_expenses() == before == 8
        assert count_expenses(demo_id) == 8


# --------------------------------------------------------------------------- #
# Profile integration                                                         #
# --------------------------------------------------------------------------- #

class TestProfileIntegration:
    def test_profile_has_add_expense_link_to_the_form(self, flask_app, alice):
        page = get_page(alice, flask_app, "profile")
        links = [a for a in page.anchors if "Add expense" in a["text"]]
        assert links, "profile page needs an 'Add expense' button/link"
        assert urlparse(links[0]["attrs"]["href"]).path == route(flask_app, "add_expense")

    def test_add_expense_link_present_for_demo_user_too(self, flask_app, demo):
        page = get_page(demo, flask_app, "profile")
        assert any(
            urlparse(a["attrs"].get("href", "")).path == route(flask_app, "add_expense")
            for a in page.anchors
        )

    def test_following_the_link_opens_the_form(self, flask_app, alice):
        page = get_page(alice, flask_app, "profile")
        href = next(a["attrs"]["href"] for a in page.anchors if "Add expense" in a["text"])
        resp = alice.get(href)
        assert resp.status_code == 200
        assert Page(resp.get_data(as_text=True)).category_options() == CATEGORIES

    def test_new_expense_is_listed_first_in_recent_transactions(self, flask_app, demo):
        post_expense(demo, flask_app, description="Dinner NEWEST")
        page = get_page(demo, flask_app, "profile")
        assert "Dinner NEWEST" in page.html
        newest = page.html.index("Dinner NEWEST")
        for old in DEMO_DESCRIPTIONS:
            assert newest < page.html.index(old), (
                f"new expense dated today should be listed above {old!r}"
            )

    def test_total_and_count_rise_by_the_new_expense(self, flask_app, demo):
        demo_id = dbmod.get_user_by_email(DEMO_EMAIL)["id"]
        before_total = fetch_all(
            "SELECT SUM(amount) FROM expenses WHERE user_id = ?", (demo_id,)
        )[0][0]
        before = get_page(demo, flask_app, "profile")
        assert before.count == 8
        assert before.total == inr(before_total)
        post_expense(demo, flask_app, amount="349.50")
        after = get_page(demo, flask_app, "profile")
        assert after.count == 9, "transaction count must go up by 1"
        assert after.total == inr(before_total + 349.50), "total must go up by 349.50"

    def test_flash_message_appears_at_top_of_profile_after_add(self, flask_app, demo):
        resp = post_expense(demo, flask_app, follow_redirects=True)
        body = resp.get_data(as_text=True)
        assert FLASH_MSG in body
        assert body.index(FLASH_MSG) < body.index("Total spent"), (
            "the flash message should come before the stats"
        )

    def test_first_expense_updates_empty_profile(self, flask_app, alice):
        before = get_page(alice, flask_app, "profile")
        assert before.count == 0 and before.total == inr(0)
        post_expense(alice, flask_app, amount="349.50", category="Food")
        after = get_page(alice, flask_app, "profile")
        assert after.count == 1
        assert after.total == inr(349.50)
        assert after.top_category == "Food"
        assert after.percentages == [100]

    def test_category_breakdown_percentages_follow_new_expenses(self, flask_app, alice):
        post_expense(alice, flask_app, amount="100", category="Food")
        post_expense(alice, flask_app, amount="300", category="Transport")
        page = get_page(alice, flask_app, "profile")
        assert sorted(page.percentages) == [25, 75]
        assert page.top_category == "Transport"
        assert page.total == inr(400)

    def test_demo_food_percentage_changes_after_adding_food(self, flask_app, demo):
        before = get_page(demo, flask_app, "profile").percentages
        post_expense(demo, flask_app, amount="5000", category="Food")
        after = get_page(demo, flask_app, "profile").percentages
        assert after != before, "category breakdown must reflect the new expense"
        assert sum(after) == 100

    def test_amount_is_shown_in_rupees_on_profile(self, flask_app, alice):
        post_expense(alice, flask_app, amount="1234.50", description="Rupee check")
        page = get_page(alice, flask_app, "profile")
        assert inr(1234.50) in page.html

    def test_follow_redirect_lands_on_profile_page(self, flask_app, alice):
        resp = post_expense(alice, flask_app, follow_redirects=True)
        page = Page(resp.get_data(as_text=True))
        assert "Total spent" in page.texts, "the redirect target must be the profile page"


class TestDateFilterIntegration:
    @pytest.fixture
    def march_expense(self, flask_app, alice):
        post_expense(alice, flask_app, date="2025-03-05", amount="200.50", description="MARCH-ITEM")
        return alice

    def test_expense_appears_in_matching_custom_range(self, flask_app, march_expense):
        page = get_page(march_expense, flask_app, "profile", start="2025-03-01", end="2025-03-31")
        assert "MARCH-ITEM" in page.html
        assert page.count == 1
        assert page.total == inr(200.50)

    def test_expense_appears_with_only_start_before_it(self, flask_app, march_expense):
        page = get_page(march_expense, flask_app, "profile", start="2025-03-05")
        assert page.count == 1

    def test_expense_appears_with_single_day_range(self, flask_app, march_expense):
        page = get_page(march_expense, flask_app, "profile", start="2025-03-05", end="2025-03-05")
        assert "MARCH-ITEM" in page.html

    @pytest.mark.parametrize(
        "params",
        [
            {"start": "2025-04-01", "end": "2025-04-30"},
            {"start": "2025-01-01", "end": "2025-03-04"},
            {"start": "2025-03-06"},
            {"end": "2025-03-04"},
        ],
    )
    def test_expense_hidden_from_ranges_that_exclude_it(self, flask_app, march_expense, params):
        page = get_page(march_expense, flask_app, "profile", **params)
        assert "MARCH-ITEM" not in page.html
        assert page.count == 0
        assert page.total == inr(0)

    def test_old_expense_is_excluded_from_this_month_preset(self, flask_app, march_expense):
        today = date.today()
        page = get_page(
            march_expense, flask_app, "profile",
            start=today.replace(day=1).isoformat(), end=today.isoformat(),
        )
        assert "MARCH-ITEM" not in page.html

    def test_old_expense_still_in_all_time_view(self, flask_app, march_expense):
        page = get_page(march_expense, flask_app, "profile")
        assert "MARCH-ITEM" in page.html
        assert page.count == 1

    def test_expense_dated_today_appears_in_this_month_and_30_days(self, flask_app, alice):
        today = date.today()
        post_expense(alice, flask_app, description="TODAY-ITEM")
        for start in (today.replace(day=1), today - timedelta(days=29)):
            page = get_page(alice, flask_app, "profile", start=start.isoformat(), end=today.isoformat())
            assert "TODAY-ITEM" in page.html, f"expected today's expense in range from {start}"


# --------------------------------------------------------------------------- #
# Edit / delete remain stubs                                                  #
# --------------------------------------------------------------------------- #

class TestOtherStubsUntouched:
    def test_edit_route_is_still_a_stub(self, flask_app, alice):
        resp = alice.get(route(flask_app, "edit_expense", id=1))
        assert resp.status_code == 200
        body = resp.get_data(as_text=True)
        assert "Step 8" in body, "edit must still be the Step 8 placeholder"
        assert 'name="amount"' not in body

    def test_delete_route_is_still_a_stub(self, flask_app, alice):
        resp = alice.get(route(flask_app, "delete_expense", id=1))
        assert resp.status_code == 200
        assert "Step 9" in resp.get_data(as_text=True), "delete must still be the Step 9 placeholder"

    def test_delete_stub_does_not_remove_rows(self, flask_app, demo):
        before = count_expenses()
        demo.get(route(flask_app, "delete_expense", id=1))
        assert count_expenses() == before == 8

    def test_edit_stub_does_not_change_rows(self, flask_app, demo):
        before = fetch_all("SELECT * FROM expenses ORDER BY id")
        demo.get(route(flask_app, "edit_expense", id=1))
        assert fetch_all("SELECT * FROM expenses ORDER BY id") == before


# --------------------------------------------------------------------------- #
# Database helper: create_expense()                                           #
# --------------------------------------------------------------------------- #

class TestCreateExpenseHelper:
    def test_returns_new_id_and_inserts_row(self, flask_app, alice_id):
        new_id = dbmod.create_expense(alice_id, 349.50, "Food", "2025-03-05", "Dinner")
        assert isinstance(new_id, int) and new_id > 0
        assert fetch_all(
            "SELECT id, user_id, amount, category, date, description FROM expenses"
        ) == [(new_id, alice_id, 349.50, "Food", "2025-03-05", "Dinner")]

    def test_none_description_is_stored_as_null(self, flask_app, alice_id):
        dbmod.create_expense(alice_id, 10.0, "Other", "2025-03-05", None)
        assert fetch_all("SELECT description FROM expenses")[0][0] is None

    def test_successive_calls_return_distinct_increasing_ids(self, flask_app, alice_id):
        first = dbmod.create_expense(alice_id, 1.0, "Food", "2025-01-01", None)
        second = dbmod.create_expense(alice_id, 2.0, "Food", "2025-01-02", None)
        assert second > first

    def test_sql_metacharacters_are_treated_as_data(self, flask_app, alice_id):
        evil = "'); DROP TABLE expenses; --"
        dbmod.create_expense(alice_id, 1.0, "Food", "2025-01-01", evil)
        assert fetch_all("SELECT description FROM expenses") == [(evil,)]

    def test_unknown_user_is_not_inserted(self, flask_app):
        try:
            result = dbmod.create_expense(424242, 1.0, "Food", "2025-01-01", None)
        except sqlite3.IntegrityError:
            result = None
        assert result is None, "foreign keys are enforced, so no id may be returned"
        assert count_expenses() == 0, "no orphan expense may be stored"


# --------------------------------------------------------------------------- #
# Source-level rules from the spec's Definition of done                       #
# --------------------------------------------------------------------------- #

class TestSourceRules:
    def test_app_py_contains_no_sql(self):
        source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
        assert not re.search(r"SELECT|INSERT|execute\(", source), (
            "all SQL must live in database/db.py"
        )

    def test_expense_form_css_contains_no_hex_colours(self):
        css = (PROJECT_ROOT / "static" / "css" / "expense-form.css").read_text(encoding="utf-8")
        assert not re.search(
            r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b", css
        ), "use CSS variables, never hard-coded hex colours"

    def test_add_expense_template_has_no_hardcoded_internal_urls_or_inline_style(self):
        html = (PROJECT_ROOT / "templates" / "add_expense.html").read_text(encoding="utf-8")
        assert "<style" not in html, "page styles belong in expense-form.css"
        assert not re.search(r"""(?:href|action)\s*=\s*["']/(?!/)""", html), (
            "internal links must use url_for()"
        )

    def test_add_expense_template_extends_base(self):
        html = (PROJECT_ROOT / "templates" / "add_expense.html").read_text(encoding="utf-8")
        assert re.search(r"""{%\s*extends\s+["']base\.html["']\s*%}""", html)
