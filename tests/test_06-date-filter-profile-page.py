"""Tests for Step 06: date filter on the profile page.

Written from the spec (.claude/specs/06-date-filter-profile-page.md), not from
the implementation. Every test runs against a throwaway SQLite file; the real
``expense_tracker.db`` is never touched.

Run with:  pytest tests/test_06-date-filter-profile-page.py -v
"""
import calendar
import re
import sys
from contextlib import closing
from datetime import date, timedelta
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from flask import url_for

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import database.db as dbmod  # noqa: E402  (importing it has no side effects)

PRESET_ORDER = ["all", "month", "30d", "3m", "6m"]
PRESET_LABELS = {
    "all": "All time",
    "month": "This month",
    "30d": "Last 30 days",
    "3m": "Last 3 months",
    "6m": "Last 6 months",
}
START_AFTER_END_MSG = "Start date must be on or before end date."
EMPTY_PERIOD_MSG = "No expenses in this period."

# Alice's fixed, deterministic expenses: (date, category, amount, description)
ALICE_EXPENSES = [
    ("2025-01-15", "Food", 100.00, "Jan food"),
    ("2025-02-10", "Transport", 50.00, "Feb bus"),
    ("2025-03-05", "Food", 200.50, "Mar grocery"),
    ("2025-03-20", "Shopping", 349.50, "Mar shoes"),
    ("2025-06-30", "Bills", 1000.00, "June bill"),
]
ALICE_DESCRIPTIONS = [e[3] for e in ALICE_EXPENSES]

# Bob's expenses must never be visible to Alice, under any filter.
BOB_EXPENSES = [
    ("2025-03-10", "Food", 9999.00, "OTHERUSER secret"),
    ("2025-06-30", "Bills", 5000.00, "OTHERUSER bill"),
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


def add_expenses(user_id, expenses):
    with closing(dbmod.get_db()) as conn, conn:
        conn.executemany(
            "INSERT INTO expenses (user_id, amount, category, date, description) "
            "VALUES (?, ?, ?, ?, ?)",
            [(user_id, amt, cat, d, desc) for d, cat, amt, desc in expenses],
        )


def login(flask_app, client, email, password="password123"):
    resp = client.post(
        route(flask_app, "login"), data={"email": email, "password": password}
    )
    assert resp.status_code == 302, f"login for {email} should redirect"
    return client


def fetch_all(sql, params=()):
    with closing(dbmod.get_db()) as conn:
        return [tuple(r) for r in conn.execute(sql, params).fetchall()]


def inr(value):
    return f"₹{value:,.2f}"


def months_ago(d, n):
    """Independent implementation of the spec's 'N calendar months ago, clamped'."""
    year, month = divmod(d.year * 12 + d.month - 1 - n, 12)
    month += 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


def expected_presets(today):
    """The spec's preset table: key -> (start, end) as ISO strings or None."""
    return {
        "all": (None, None),
        "month": (today.replace(day=1).isoformat(), today.isoformat()),
        "30d": ((today - timedelta(days=29)).isoformat(), today.isoformat()),
        "3m": (months_ago(today, 3).isoformat(), today.isoformat()),
        "6m": (months_ago(today, 6).isoformat(), today.isoformat()),
    }


def first_matching_preset(presets, bounds):
    """Presets are matched in spec order; the first with equal bounds wins."""
    for key in PRESET_ORDER:
        if presets[key] == bounds:
            return key
    return None


class Page(HTMLParser):
    """Minimal structural view of a rendered page."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.html = html
        self.texts = []       # non-blank text nodes, stripped, in order
        self.anchors = []     # {"attrs": {...}, "text": str}
        self.forms = []       # {"attrs": {...}, "inputs": [...], "buttons": [...]}
        self._anchor = None
        self._button = None
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "a":
            self._anchor = {"attrs": attrs, "text": ""}
        elif tag == "form":
            self.forms.append({"attrs": attrs, "inputs": [], "buttons": []})
        elif tag == "input" and self.forms:
            self.forms[-1]["inputs"].append(attrs)
        elif tag == "button" and self.forms:
            self._button = {"attrs": attrs, "text": ""}

    def handle_endtag(self, tag):
        if tag == "a" and self._anchor is not None:
            self._anchor["text"] = " ".join(self._anchor["text"].split())
            self.anchors.append(self._anchor)
            self._anchor = None
        elif tag == "button" and self._button is not None:
            self._button["text"] = " ".join(self._button["text"].split())
            self.forms[-1]["buttons"].append(self._button)
            self._button = None
        elif tag == "form":
            pass

    def handle_data(self, data):
        if self._anchor is not None:
            self._anchor["text"] += data
        if self._button is not None:
            self._button["text"] += data
        if data.strip():
            self.texts.append(" ".join(data.split()))

    # ---- stat cards: label node, then value node, then hint node ----
    def _after(self, label, offset=1):
        assert label in self.texts, f"expected a {label!r} stat label on the page"
        return self.texts[self.texts.index(label) + offset]

    @property
    def total(self):
        return self._after("Total spent")

    @property
    def total_hint(self):
        return self._after("Total spent", 2)

    @property
    def count(self):
        return int(self._after("Transactions"))

    @property
    def count_hint(self):
        return self._after("Transactions", 2)

    @property
    def top_category(self):
        return self._after("Top category")

    @property
    def percentages(self):
        return [int(t[:-1]) for t in self.texts if re.fullmatch(r"\d+%", t)]

    # ---- filter bar ----
    def preset_links(self):
        labels = set(PRESET_LABELS.values())
        return {a["text"]: a for a in self.anchors if a["text"] in labels}

    def active_presets(self):
        return [
            text
            for text, a in self.preset_links().items()
            if a["attrs"].get("aria-current") == "page"
        ]

    def clear_links(self):
        return [a for a in self.anchors if a["text"] == "Clear"]

    def filter_form(self):
        for form in self.forms:
            if any(i.get("name") == "start" for i in form["inputs"]):
                return form
        raise AssertionError("no filter form with a 'start' input on the page")

    def date_input(self, name):
        for i in self.filter_form()["inputs"]:
            if i.get("name") == name:
                return i
        raise AssertionError(f"no date input named {name!r}")


def get_profile(client, flask_app, **params):
    params = {k: v for k, v in params.items() if v is not None}
    resp = client.get(route(flask_app, "profile"), query_string=params)
    assert resp.status_code == 200, f"/profile {params} returned {resp.status_code}"
    return Page(resp.get_data(as_text=True))


def assert_shows_only(page, shown, universe=ALICE_DESCRIPTIONS):
    for desc in universe:
        if desc in shown:
            assert desc in page.html, f"{desc!r} should be listed"
        else:
            assert desc not in page.html, f"{desc!r} should be filtered out"


@pytest.fixture
def world(flask_app):
    """Alice (with fixed-date expenses) and Bob (with expenses that must not leak)."""
    alice = add_user("Alice Anderson", "alice@example.com")
    bob = add_user("Bob Brown", "bob@example.com")
    add_expenses(alice, ALICE_EXPENSES)
    add_expenses(bob, BOB_EXPENSES)
    return {"alice": alice, "bob": bob}


@pytest.fixture
def alice(flask_app, world, client):
    """Test client signed in as Alice."""
    return login(flask_app, client, "alice@example.com")


# --------------------------------------------------------------------------- #
# Auth guard                                                                  #
# --------------------------------------------------------------------------- #

class TestAuthGuard:
    @pytest.mark.parametrize(
        "query",
        [
            {},
            {"start": "2026-01-01"},
            {"start": "2025-01-01", "end": "2025-12-31"},
            {"start": "garbage"},
        ],
    )
    def test_profile_signed_out_redirects_to_login(self, flask_app, client, world, query):
        resp = client.get(route(flask_app, "profile"), query_string=query)
        assert resp.status_code == 302, "guests must be redirected"
        assert urlparse(resp.headers["Location"]).path == route(flask_app, "login")

    def test_signed_out_response_leaks_no_expense_data(self, flask_app, client, world):
        resp = client.get(
            route(flask_app, "profile"),
            query_string={"start": "2025-01-01", "end": "2025-12-31"},
        )
        body = resp.get_data(as_text=True)
        for desc in ALICE_DESCRIPTIONS:
            assert desc not in body, "redirect body must not contain expense data"


# --------------------------------------------------------------------------- #
# No parameters: all time                                                     #
# --------------------------------------------------------------------------- #

class TestAllTimeDefault:
    def test_no_params_shows_all_time_figures(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.total == inr(1700.00)
        assert page.count == 5
        assert page.top_category == "Bills"
        assert_shows_only(page, ALICE_DESCRIPTIONS)

    def test_no_params_marks_all_time_as_only_active_preset(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.active_presets() == ["All time"]

    def test_no_params_stat_hints_read_all_time(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.total_hint == "All time"
        assert page.count_hint == "All time"

    def test_no_params_has_no_clear_link_and_no_error(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.clear_links() == [], "Clear is only shown when a filter is active"
        assert START_AFTER_END_MSG not in page.html
        assert EMPTY_PERIOD_MSG not in page.html

    def test_no_params_date_inputs_are_empty(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.date_input("start").get("value", "") == ""
        assert page.date_input("end").get("value", "") == ""

    def test_user_with_no_expenses_and_no_filter_does_not_use_period_wording(
        self, flask_app, client
    ):
        add_user("Empty Eve", "eve@example.com")
        login(flask_app, client, "eve@example.com")
        page = get_profile(client, flask_app)
        assert page.total == inr(0)
        assert page.count == 0
        assert page.top_category == "—"
        assert EMPTY_PERIOD_MSG not in page.html, (
            "unfiltered empty states keep their old wording"
        )

    def test_seeded_demo_user_all_time_matches_database(self, flask_app, client):
        dbmod.seed_db()
        demo_id = dbmod.get_user_by_email("demo@spendly.com")["id"]
        expected_total = fetch_all(
            "SELECT SUM(amount) FROM expenses WHERE user_id = ?", (demo_id,)
        )[0][0]
        expected_count = fetch_all(
            "SELECT COUNT(*) FROM expenses WHERE user_id = ?", (demo_id,)
        )[0][0]
        login(flask_app, client, "demo@spendly.com", "demo123")
        page = get_profile(client, flask_app)
        assert page.total == inr(expected_total)
        assert page.count == expected_count == 8
        assert page.active_presets() == ["All time"]

    def test_seeded_demo_user_this_month_covers_all_seeded_expenses(
        self, flask_app, client
    ):
        # Seed data is spread between the 1st of this month and today.
        dbmod.seed_db()
        demo_id = dbmod.get_user_by_email("demo@spendly.com")["id"]
        expected_total = fetch_all(
            "SELECT SUM(amount) FROM expenses WHERE user_id = ?", (demo_id,)
        )[0][0]
        login(flask_app, client, "demo@spendly.com", "demo123")
        today = date.today()
        page = get_profile(
            client, flask_app,
            start=today.replace(day=1).isoformat(), end=today.isoformat(),
        )
        assert page.count == 8
        assert page.total == inr(expected_total)
        assert page.total_hint == "This month"


# --------------------------------------------------------------------------- #
# Filter bar markup                                                           #
# --------------------------------------------------------------------------- #

class TestFilterBar:
    def test_all_five_preset_links_are_present(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert set(page.preset_links()) == set(PRESET_LABELS.values())

    def test_preset_links_point_to_profile_with_spec_bounds(self, flask_app, alice):
        today = date.today()
        expected = expected_presets(today)
        page = get_profile(alice, flask_app)
        links = page.preset_links()
        for key, label in PRESET_LABELS.items():
            parsed = urlparse(links[label]["attrs"]["href"])
            qs = parse_qs(parsed.query)
            assert parsed.path == route(flask_app, "profile"), f"{label} link path"
            start, end = expected[key]
            if start is None:
                assert "start" not in qs and "end" not in qs, (
                    "All time link must carry no date parameters"
                )
            else:
                assert qs.get("start") == [start], f"{label} start"
                assert qs.get("end") == [end], f"{label} end"

    def test_filter_form_is_get_to_profile_with_date_inputs(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        form = page.filter_form()
        assert form["attrs"].get("method", "").lower() == "get"
        assert urlparse(form["attrs"]["action"]).path == route(flask_app, "profile")
        assert page.date_input("start").get("type") == "date"
        assert page.date_input("end").get("type") == "date"

    def test_date_inputs_have_aria_labels(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.date_input("start").get("aria-label") == "Start date"
        assert page.date_input("end").get("aria-label") == "End date"

    def test_form_has_apply_button_and_to_separator(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        buttons = page.filter_form()["buttons"]
        assert any(b["text"] == "Apply" for b in buttons), "expected an Apply button"
        assert "to" in page.texts, "inputs are laid out as '[start] to [end]'"

    def test_inputs_are_prefilled_with_active_custom_range(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        assert page.date_input("start").get("value") == "2025-03-01"
        assert page.date_input("end").get("value") == "2025-03-31"

    def test_inputs_are_prefilled_with_active_preset_range(self, flask_app, alice):
        today = date.today()
        start, end = expected_presets(today)["30d"]
        page = get_profile(alice, flask_app, start=start, end=end)
        assert page.date_input("start").get("value") == start
        assert page.date_input("end").get("value") == end

    def test_clear_link_shown_when_filter_active_and_returns_to_profile(
        self, flask_app, alice
    ):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        clears = page.clear_links()
        assert len(clears) == 1, "exactly one Clear link while a filter is active"
        parsed = urlparse(clears[0]["attrs"]["href"])
        assert parsed.path == route(flask_app, "profile")
        assert parsed.query == "", "Clear must drop all filter parameters"

    @pytest.mark.parametrize(
        "params", [{"start": "2025-03-01"}, {"end": "2025-03-31"}]
    )
    def test_clear_link_shown_for_one_sided_filters(self, flask_app, alice, params):
        page = get_profile(alice, flask_app, **params)
        assert len(page.clear_links()) == 1

    def test_following_clear_restores_all_time_data(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        href = page.clear_links()[0]["attrs"]["href"]
        resp = alice.get(href)
        restored = Page(resp.get_data(as_text=True))
        assert restored.count == 5
        assert restored.active_presets() == ["All time"]
        assert restored.clear_links() == []


# --------------------------------------------------------------------------- #
# Presets (relative to today)                                                 #
# --------------------------------------------------------------------------- #

class TestPresets:
    @pytest.fixture
    def relative_expenses(self, flask_app, client):
        """Expenses placed on and just outside each preset boundary."""
        today = date.today()
        first = today.replace(day=1)
        m3, m6 = months_ago(today, 3), months_ago(today, 6)
        one = timedelta(days=1)
        rows = [
            (today, "E-today"),
            (first, "E-first-of-month"),
            (first - one, "E-before-month"),
            (today - timedelta(days=29), "E-day-29"),
            (today - timedelta(days=30), "E-day-30"),
            (m3, "E-3m-boundary"),
            (m3 - one, "E-before-3m"),
            (m6, "E-6m-boundary"),
            (m6 - one, "E-before-6m"),
        ]
        user_id = add_user("Rel User", "rel@example.com")
        data = [(d.isoformat(), "Food", 10.0 * (i + 1), desc)
                for i, (d, desc) in enumerate(rows)]
        add_expenses(user_id, data)
        login(flask_app, client, "rel@example.com")
        return data

    @pytest.mark.parametrize("key", PRESET_ORDER)
    def test_preset_filters_to_spec_range_inclusive(
        self, flask_app, client, relative_expenses, key
    ):
        start, end = expected_presets(date.today())[key]
        page = get_profile(client, flask_app, start=start, end=end)
        in_range = [
            row for row in relative_expenses
            if (start is None or row[0] >= start) and (end is None or row[0] <= end)
        ]
        universe = [row[3] for row in relative_expenses]
        assert_shows_only(page, [r[3] for r in in_range], universe)
        assert page.count == len(in_range), f"{key}: transaction count"
        assert page.total == inr(sum(r[2] for r in in_range)), f"{key}: total"

    @pytest.mark.parametrize("key", PRESET_ORDER)
    def test_preset_is_active_and_hint_matches_label(self, flask_app, alice, key):
        presets = expected_presets(date.today())
        start, end = presets[key]
        page = get_profile(alice, flask_app, start=start, end=end)
        expected_key = first_matching_preset(presets, (start, end))
        assert page.active_presets() == [PRESET_LABELS[expected_key]], (
            "exactly one preset is active; ties go to the earlier preset"
        )
        assert page.total_hint == PRESET_LABELS[expected_key]
        assert page.count_hint == PRESET_LABELS[expected_key]

    def test_custom_range_has_no_active_preset(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        assert page.active_presets() == []

    @pytest.mark.parametrize(
        "frozen, expected_3m, expected_6m",
        [
            (date(2026, 5, 31), "2026-02-28", "2025-11-30"),
            (date(2024, 5, 31), "2024-02-29", "2023-11-30"),
            (date(2026, 8, 31), "2026-05-31", "2026-02-28"),
            (date(2026, 1, 15), "2025-10-15", "2025-07-15"),
        ],
    )
    def test_preset_month_arithmetic_clamps_to_month_end(
        self, flask_app, app_module, alice, monkeypatch,
        frozen, expected_3m, expected_6m,
    ):
        # "Today" must be computed per request, so freezing it must change the links.
        if not hasattr(app_module, "date"):
            pytest.skip("app module does not expose `date`; cannot freeze today")

        class FrozenDate(date):
            @classmethod
            def today(cls):
                return frozen

        monkeypatch.setattr(app_module, "date", FrozenDate)
        page = get_profile(alice, flask_app)
        links = page.preset_links()
        qs3 = parse_qs(urlparse(links["Last 3 months"]["attrs"]["href"]).query)
        qs6 = parse_qs(urlparse(links["Last 6 months"]["attrs"]["href"]).query)
        assert qs3["start"] == [expected_3m]
        assert qs3["end"] == [frozen.isoformat()]
        assert qs6["start"] == [expected_6m]
        assert qs6["end"] == [frozen.isoformat()]
        qsm = parse_qs(urlparse(links["This month"]["attrs"]["href"]).query)
        assert qsm["start"] == [frozen.replace(day=1).isoformat()]
        qs30 = parse_qs(urlparse(links["Last 30 days"]["attrs"]["href"]).query)
        assert qs30["start"] == [(frozen - timedelta(days=29)).isoformat()]


# --------------------------------------------------------------------------- #
# Custom ranges                                                               #
# --------------------------------------------------------------------------- #

class TestCustomRange:
    def test_closed_range_limits_stats_transactions_and_categories(
        self, flask_app, alice
    ):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        assert page.total == inr(550.00)
        assert page.count == 2
        assert page.top_category == "Shopping"
        assert_shows_only(page, ["Mar grocery", "Mar shoes"])
        assert "Bills" not in page.texts and "Transport" not in page.texts

    def test_closed_range_stats_match_manual_sql(self, flask_app, alice, world):
        start, end = "2025-02-01", "2025-06-01"
        total, count = fetch_all(
            "SELECT SUM(amount), COUNT(*) FROM expenses "
            "WHERE user_id = ? AND date >= ? AND date <= ?",
            (world["alice"], start, end),
        )[0]
        page = get_profile(alice, flask_app, start=start, end=end)
        assert page.total == inr(total)
        assert page.count == count
        assert 0 < count < 5, "range should cover only some expenses"

    def test_custom_range_label_in_stat_hints(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-01", end="2025-03-31")
        label = "01 Mar 2025 – 31 Mar 2025"
        assert page.total_hint == label
        assert page.count_hint == label

    def test_only_start_filters_from_date_onward(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-10")
        assert_shows_only(page, ["Mar shoes", "June bill"])
        assert page.count == 2
        assert page.total == inr(1349.50)
        assert page.top_category == "Bills"
        assert page.total_hint == "From 10 Mar 2025"
        assert page.count_hint == "From 10 Mar 2025"
        assert page.active_presets() == []

    def test_only_end_filters_up_to_and_including_date(self, flask_app, alice):
        page = get_profile(alice, flask_app, end="2025-02-10")
        assert_shows_only(page, ["Jan food", "Feb bus"])
        assert page.count == 2
        assert page.total == inr(150.00)
        assert page.total_hint == "Until 10 Feb 2025"
        assert page.count_hint == "Until 10 Feb 2025"

    def test_bounds_are_inclusive_on_both_ends(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-05", end="2025-03-20")
        assert_shows_only(page, ["Mar grocery", "Mar shoes"])
        assert page.count == 2

    def test_range_just_inside_the_edges_excludes_boundary_expenses(
        self, flask_app, alice
    ):
        page = get_profile(alice, flask_app, start="2025-03-06", end="2025-03-19")
        assert page.count == 0
        assert_shows_only(page, [])

    def test_single_day_range_shows_only_that_days_expenses(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-05", end="2025-03-05")
        assert_shows_only(page, ["Mar grocery"])
        assert page.count == 1
        assert page.total == inr(200.50)
        assert page.top_category == "Food"

    def test_single_day_range_with_two_expenses_on_same_day(self, flask_app, client):
        user_id = add_user("Same Day", "same@example.com")
        add_expenses(user_id, [
            ("2025-05-05", "Food", 10.00, "SD one"),
            ("2025-05-05", "Food", 15.25, "SD two"),
            ("2025-05-06", "Food", 99.00, "SD next day"),
        ])
        login(flask_app, client, "same@example.com")
        page = get_profile(client, flask_app, start="2025-05-05", end="2025-05-05")
        assert page.count == 2
        assert page.total == inr(25.25)
        assert "SD next day" not in page.html

    def test_category_percentages_sum_to_100_in_filtered_range(self, flask_app, client):
        user_id = add_user("Thirds", "thirds@example.com")
        add_expenses(user_id, [
            ("2025-07-01", "Food", 100.00, "T food"),
            ("2025-07-02", "Transport", 100.00, "T transport"),
            ("2025-07-03", "Bills", 100.00, "T bills"),
            ("2025-08-01", "Other", 777.00, "T outside"),
        ])
        login(flask_app, client, "thirds@example.com")
        page = get_profile(client, flask_app, start="2025-07-01", end="2025-07-31")
        assert len(page.percentages) == 3
        assert sum(page.percentages) == 100, (
            f"percentages {page.percentages} must add up to exactly 100"
        )

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"start": "2025-03-01", "end": "2025-03-31"},
            {"start": "2025-01-01", "end": "2025-02-28"},
            {"start": "2025-03-10"},
        ],
    )
    def test_category_percentages_sum_to_100_for_any_nonempty_range(
        self, flask_app, alice, params
    ):
        page = get_profile(alice, flask_app, **params)
        assert page.count > 0
        assert sum(page.percentages) == 100

    def test_top_category_follows_the_filtered_range(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-02-01", end="2025-02-28")
        assert page.top_category == "Transport"

    def test_large_total_uses_thousands_separator(self, flask_app, alice):
        page = get_profile(alice, flask_app)
        assert page.total == "₹1,700.00"


# --------------------------------------------------------------------------- #
# Empty ranges                                                                #
# --------------------------------------------------------------------------- #

class TestEmptyRange:
    @pytest.mark.parametrize(
        "params",
        [
            {"start": "2024-01-01", "end": "2024-01-31"},
            {"start": "2030-01-01"},
            {"end": "2000-01-01"},
            {"start": "2025-04-01", "end": "2025-04-01"},
        ],
    )
    def test_range_without_expenses_shows_zero_state(self, flask_app, alice, params):
        page = get_profile(alice, flask_app, **params)
        assert page.total == inr(0)
        assert page.count == 0
        assert page.top_category == "—"
        assert page.texts.count(EMPTY_PERIOD_MSG) == 2, (
            "both panels should show the filtered empty-state message"
        )
        assert_shows_only(page, [])

    def test_empty_range_percentages_do_not_render(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2024-01-01", end="2024-01-31")
        assert page.percentages == []


# --------------------------------------------------------------------------- #
# Invalid input                                                               #
# --------------------------------------------------------------------------- #

class TestInvalidInput:
    def test_start_after_end_shows_error_and_all_time_data(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-06-01", end="2025-01-01")
        assert START_AFTER_END_MSG in page.texts
        assert page.count == 5
        assert page.total == inr(1700.00)
        assert_shows_only(page, ALICE_DESCRIPTIONS)

    def test_start_after_end_keeps_entered_values_in_inputs(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-06-01", end="2025-01-01")
        assert page.date_input("start").get("value") == "2025-06-01"
        assert page.date_input("end").get("value") == "2025-01-01"

    def test_start_after_end_does_not_apply_a_filter(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-06-01", end="2025-01-01")
        assert page.clear_links() == [], "no filter is active, so no Clear link"
        assert page.total_hint == "All time"
        assert EMPTY_PERIOD_MSG not in page.html

    def test_valid_range_shows_no_error_message(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-01-01", end="2025-06-01")
        assert START_AFTER_END_MSG not in page.html

    @pytest.mark.parametrize(
        "params",
        [
            {"start": "garbage", "end": "2026-13-45"},
            {"start": "garbage"},
            {"end": "garbage"},
            {"start": "2025-02-30", "end": "2025-13-01"},
            {"start": "", "end": ""},
            {"start": "   ", "end": "   "},
            {"start": "0000-01-01", "end": "9999-99-99"},
        ],
    )
    def test_invalid_or_blank_dates_are_ignored_as_if_absent(
        self, flask_app, alice, params
    ):
        page = get_profile(alice, flask_app, **params)
        assert page.count == 5
        assert page.total == inr(1700.00)
        assert page.total_hint == "All time"
        assert START_AFTER_END_MSG not in page.html
        assert page.active_presets() == ["All time"]
        assert page.clear_links() == []

    def test_invalid_start_with_valid_end_applies_only_end(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="garbage", end="2025-02-10")
        assert_shows_only(page, ["Jan food", "Feb bus"])
        assert page.total_hint == "Until 10 Feb 2025"

    def test_valid_start_with_invalid_end_applies_only_start(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2025-03-10", end="2026-13-45")
        assert_shows_only(page, ["Mar shoes", "June bill"])
        assert page.total_hint == "From 10 Mar 2025"

    def test_unknown_extra_params_are_harmless(self, flask_app, alice):
        page = get_profile(alice, flask_app, category="Food", foo="bar")
        assert page.count == 5

    @pytest.mark.parametrize(
        "evil",
        [
            "2025-01-01' OR '1'='1",
            "'; DROP TABLE expenses; --",
            "1 OR 1=1",
            "<script>alert(1)</script>",
        ],
    )
    def test_sql_injection_and_markup_in_dates_is_safe(self, flask_app, alice, evil):
        page = get_profile(alice, flask_app, start=evil, end=evil)
        assert page.count == 5, "invalid values behave like absent ones"
        assert "<script>alert(1)</script>" not in page.html
        assert fetch_all("SELECT COUNT(*) FROM expenses")[0][0] == 7, (
            "expenses table must be intact"
        )

    def test_repeated_query_parameters_do_not_error(self, flask_app, alice):
        resp = alice.get(
            route(flask_app, "profile") + "?start=2025-03-01&start=2025-06-01&end=2025-12-31"
        )
        assert resp.status_code == 200


# --------------------------------------------------------------------------- #
# User card and data isolation                                                #
# --------------------------------------------------------------------------- #

class TestUserCardAndIsolation:
    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"start": "2025-03-01", "end": "2025-03-31"},
            {"start": "2024-01-01", "end": "2024-01-31"},
            {"start": "2025-06-01", "end": "2025-01-01"},
            {"start": "2025-03-10"},
        ],
    )
    def test_user_card_is_identical_under_every_filter(self, flask_app, alice, params):
        baseline = get_profile(alice, flask_app)
        page = get_profile(alice, flask_app, **params)
        assert "Alice Anderson" in page.texts
        assert "alice@example.com" in page.texts
        assert page._after("Member since") == baseline._after("Member since")
        assert page._after("Email") == baseline._after("Email") == "alice@example.com"

    @pytest.mark.parametrize(
        "params",
        [
            {},
            {"start": "2025-03-01", "end": "2025-03-31"},
            {"start": "2025-03-10", "end": "2025-03-10"},
            {"start": "2025-06-30"},
            {"end": "2025-12-31"},
            {"start": "2000-01-01", "end": "2100-01-01"},
            {"start": "2025-12-01", "end": "2025-01-01"},
            {"start": "garbage"},
        ],
    )
    def test_other_users_expenses_never_appear(self, flask_app, alice, params):
        page = get_profile(alice, flask_app, **params)
        assert "OTHERUSER" not in page.html
        assert inr(9999.00) not in page.html
        assert inr(5000.00) not in page.html

    def test_wide_range_total_excludes_other_users_amounts(self, flask_app, alice):
        page = get_profile(alice, flask_app, start="2000-01-01", end="2100-01-01")
        assert page.count == 5
        assert page.total == inr(1700.00)

    def test_other_user_sees_only_their_own_filtered_data(self, flask_app, world):
        bob_client = flask_app.test_client()
        login(flask_app, bob_client, "bob@example.com")
        page = get_profile(bob_client, flask_app, start="2025-03-01", end="2025-03-31")
        assert page.count == 1
        assert page.total == inr(9999.00)
        assert "OTHERUSER secret" in page.html
        for desc in ALICE_DESCRIPTIONS:
            assert desc not in page.html

    def test_user_with_no_expenses_in_range_not_polluted_by_others(
        self, flask_app, world
    ):
        add_user("Carol Clean", "carol@example.com")
        carol = flask_app.test_client()
        login(flask_app, carol, "carol@example.com")
        page = get_profile(carol, flask_app, start="2025-01-01", end="2025-12-31")
        assert page.count == 0
        assert page.total == inr(0)
        assert page.texts.count(EMPTY_PERIOD_MSG) == 2


# --------------------------------------------------------------------------- #
# Read-only behaviour                                                         #
# --------------------------------------------------------------------------- #

class TestFilterIsReadOnly:
    def test_filtered_requests_do_not_change_database_rows(self, flask_app, alice):
        before_expenses = fetch_all("SELECT * FROM expenses ORDER BY id")
        before_users = fetch_all("SELECT * FROM users ORDER BY id")
        for params in (
            {},
            {"start": "2025-03-01", "end": "2025-03-31"},
            {"start": "2025-06-01", "end": "2025-01-01"},
            {"start": "garbage"},
            {"start": "2024-01-01", "end": "2024-01-02"},
        ):
            get_profile(alice, flask_app, **params)
        assert fetch_all("SELECT * FROM expenses ORDER BY id") == before_expenses
        assert fetch_all("SELECT * FROM users ORDER BY id") == before_users


# --------------------------------------------------------------------------- #
# Database helpers (optional start/end keyword arguments)                     #
# --------------------------------------------------------------------------- #

class TestDbHelpers:
    def test_summary_without_dates_is_all_time(self, flask_app, world):
        row = dbmod.get_expense_summary(world["alice"])
        assert row["total_spent"] == pytest.approx(1700.00)
        assert row["transaction_count"] == 5

    @pytest.mark.parametrize(
        "start, end, total, count",
        [
            ("2025-03-01", "2025-03-31", 550.00, 2),
            ("2025-03-05", "2025-03-05", 200.50, 1),
            ("2025-03-10", None, 1349.50, 2),
            (None, "2025-02-10", 150.00, 2),
            ("2025-01-15", "2025-06-30", 1700.00, 5),
            ("2026-01-01", "2026-12-31", 0, 0),
        ],
    )
    def test_summary_respects_inclusive_bounds(
        self, flask_app, world, start, end, total, count
    ):
        row = dbmod.get_expense_summary(world["alice"], start=start, end=end)
        assert row["total_spent"] == pytest.approx(total)
        assert row["transaction_count"] == count

    def test_summary_ignores_other_users_under_any_range(self, flask_app, world):
        row = dbmod.get_expense_summary(world["alice"], start="2025-03-10", end="2025-03-10")
        assert row["transaction_count"] == 0, "Bob's 2025-03-10 expense must not count"

    def test_recent_without_dates_is_newest_first(self, flask_app, world):
        rows = dbmod.get_recent_expenses(world["alice"])
        dates = [r["date"] for r in rows]
        assert dates == sorted(dates, reverse=True)
        assert len(rows) == 5

    def test_recent_respects_range_and_user(self, flask_app, world):
        rows = dbmod.get_recent_expenses(
            world["alice"], start="2025-03-01", end="2025-06-30"
        )
        assert [r["description"] for r in rows] == ["June bill", "Mar shoes", "Mar grocery"]

    def test_recent_limit_applies_after_range_filter(self, flask_app):
        user_id = add_user("Many", "many@example.com")
        add_expenses(user_id, [
            (f"2025-04-{day:02d}", "Food", 1.0, f"day {day}") for day in range(1, 16)
        ] + [("2025-05-01", "Food", 1.0, "outside")])
        rows = dbmod.get_recent_expenses(user_id, limit=3, start="2025-04-01", end="2025-04-30")
        assert [r["description"] for r in rows] == ["day 15", "day 14", "day 13"]
        default = dbmod.get_recent_expenses(user_id, start="2025-04-01", end="2025-04-30")
        assert len(default) == 10, "default limit stays 10"

    def test_category_totals_without_dates_are_all_time_and_ordered(
        self, flask_app, world
    ):
        rows = dbmod.get_category_totals(world["alice"])
        assert [r["category"] for r in rows] == ["Bills", "Shopping", "Food", "Transport"]
        amounts = [r["amount"] for r in rows]
        assert amounts == sorted(amounts, reverse=True)

    def test_category_totals_respect_range_and_user(self, flask_app, world):
        rows = dbmod.get_category_totals(
            world["alice"], start="2025-03-01", end="2025-03-31"
        )
        assert [(r["category"], r["amount"]) for r in rows] == [
            ("Shopping", pytest.approx(349.50)),
            ("Food", pytest.approx(200.50)),
        ]

    def test_category_totals_empty_range_returns_no_rows(self, flask_app, world):
        assert dbmod.get_category_totals(
            world["alice"], start="2030-01-01", end="2030-12-31"
        ) == []


# --------------------------------------------------------------------------- #
# Source-level rules from the spec's Definition of done                       #
# --------------------------------------------------------------------------- #

class TestSourceRules:
    def test_app_py_contains_no_sql(self):
        source = (PROJECT_ROOT / "app.py").read_text(encoding="utf-8")
        assert not re.search(r"SELECT|INSERT|execute\(", source), (
            "all SQL must live in database/db.py"
        )

    def test_db_py_does_not_build_sql_with_fstrings_or_concatenation(self):
        source = (PROJECT_ROOT / "database" / "db.py").read_text(encoding="utf-8")
        for lineno, line in enumerate(source.splitlines(), start=1):
            if re.search(r"\b(SELECT|INSERT|UPDATE|DELETE|WHERE)\b", line):
                assert not re.search(r"""\bf["']""", line), (
                    f"db.py:{lineno} builds SQL with an f-string"
                )
                assert ".format(" not in line, (
                    f"db.py:{lineno} builds SQL with str.format"
                )
                assert not re.search(r"""["']\s*(\+|%)\s|\s(\+|%)\s*["']""", line), (
                    f"db.py:{lineno} builds SQL with + or % string building"
                )

    def test_profile_css_contains_no_hex_colours(self):
        css = (PROJECT_ROOT / "static" / "css" / "profile.css").read_text(encoding="utf-8")
        assert not re.search(
            r"#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})\b", css
        ), "use CSS variables, never hard-coded hex colours"

