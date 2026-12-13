# Spec: Date Filter for Profile Page

## Overview
Step 05 wired `/profile` to the database, but every figure is all-time: total
spent, transaction count, top category, recent transactions and the category
breakdown. This step adds a date filter so a user can narrow all of those
figures to a period. They can pick a preset (All time, This month, Last 30
days, Last 3 months, Last 6 months) or enter a custom start and end date. The filter is a plain GET form and
a set of preset links on the profile page. It is driven by two optional query
parameters, `start` and `end` (ISO `YYYY-MM-DD`), so a filtered view can be
bookmarked and survives a reload. Filtering happens in SQL: the existing
`database/db.py` helpers gain optional date bounds. The user card (name, email,
member since) is not affected. This step leaves the page ready for steps 07–09
(add, edit, delete), whose changes will show up in whichever period is
selected.

## Depends on
- Step 01: Database setup. `expenses.date` is stored as ISO `YYYY-MM-DD`
  text, so string comparison orders it correctly.
- Step 03: Login and Logout. Supplies `session["user_id"]`.
- Step 04: Profile Page Design. Supplies `profile.html` and `profile.css`.
- Step 05: Backend Routes for Profile Page. Supplies `build_profile()`,
  `get_expense_summary()`, `get_recent_expenses()`, `get_category_totals()`
  and the template's empty states.

## Routes
No new routes.

- `GET /profile` (changed): accepts optional query parameters `start` and
  `end` (`YYYY-MM-DD`, both inclusive). Renders the profile with stats,
  transactions and categories limited to that range. Access: logged-in only
  (guests are still redirected to `/login`).
  - No parameters: all time, which is the same as today's behaviour.
  - Only `start`: from that date onward. Only `end`: up to and including that
    date.
  - A value that is not a valid ISO date is ignored, as if it were absent.
  - `start` later than `end`: the filter is not applied. The page shows all-time
    data plus an inline error message ("Start date must be on or before end
    date."). The form keeps the values the user entered.

Preset links, each built with `url_for('profile', ...)`:

| Preset | `start` | `end` |
|---|---|---|
| All time | none | none |
| This month | 1st of the current month | today |
| Last 30 days | today − 29 days | today |
| Last 3 months | same day 3 calendar months ago (clamped to month end) | today |
| Last 6 months | same day 6 calendar months ago (clamped to month end) | today |

Presets are matched in this order, so when two have the same bounds the
earlier one is active (e.g. "This month" over "Last 30 days" on the 30th).

## Database changes
No database changes. No new tables, columns or indexes.

Changed read-only helpers in `database/db.py`. Each one gains keyword
arguments `start=None, end=None` (ISO strings or `None`):

| Function | Change |
|---|---|
| `get_expense_summary(user_id, start=None, end=None)` | `SUM` / `COUNT` only over expenses in range |
| `get_recent_expenses(user_id, limit=10, start=None, end=None)` | Newest `limit` expenses in range |
| `get_category_totals(user_id, start=None, end=None)` | Per-category totals in range, same `ORDER BY` |

Express optional bounds with fixed SQL and parameters. Do not build the SQL
string conditionally. For example:

```sql
WHERE user_id = ?
  AND (? IS NULL OR date >= ?)
  AND (? IS NULL OR date <= ?)
```

Pass the parameters as `(user_id, start, start, end, end)`. Existing callers
that pass no dates must keep working unchanged.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Add a filter bar between the user card and the stat cards:
    - Preset links: All time, This month, Last 30 days, Last 3 months, Last 6
      months. The link that matches
      the current range gets an active class and `aria-current="page"`.
    - A `<form method="get" action="{{ url_for('profile') }}">` with two
      `<input type="date">` fields named `start` and `end`, laid out as
      "[start] to [end]". There are no visible labels: each input has an
      `aria-label` ("Start date" / "End date"). Then an "Apply" button. The inputs are pre-filled with the
      active range.
    - A "Clear" link to `url_for('profile')`, shown only when a filter is
      active.
    - The inline error message when `start` > `end`.
  - Replace the hard-coded "All time" stat-card hints with the active range
    label: "All time", "This month", "Last 30 days", "Last 3 months",
    "Last 6 months", or a custom range such as
    "01 Dec 2026 – 13 Dec 2026". "From 01 Dec 2026" and "Until 13 Dec 2026"
    cover the one-sided ranges.
  - The empty-state messages should say "No expenses in this period." when a
    filter is active, and keep their current wording when it is not.
  - Keep the rest unchanged: the user card, the class names, the `inr()` macro
    and the date formatting.

## Files to change
- `database/db.py`: add optional `start` / `end` bounds to the three
  expense helpers, as described above.
- `app.py`:
  - Add a helper, e.g. `parse_date_range(args)`, that reads `start` and `end`
    from `request.args` and returns a small dict with:
    - `start` and `end` as `date` objects or `None`
    - `label`, the human-readable range label
    - `preset`: `"all"`, `"month"`, `"30d"`, `"3m"`, `"6m"` or `None` for a
      custom range
    - `error`, a message or `None`
    It uses `date.fromisoformat()` and treats a value it cannot parse as
    absent.
  - Add a helper that returns the preset links' `start` / `end` values relative
    to `date.today()`.
  - Have `build_profile(user_id, start=None, end=None)` and the `load_*`
    helpers pass the ISO bounds through to the db helpers. `user` /
    `member_since` stays unfiltered.
  - `profile()` stays thin: it does the guest check, parses the range,
    builds the profile, and renders it with the range info and the presets.
- `templates/profile.html`: the filter bar and label changes above.
- `static/css/profile.css`: styles for the filter bar, the preset links (the
  active state included), the date inputs, the error message, and the
  responsive stacking under 640px.

## Files to create
None. Per project convention, verify manually or with a throwaway scratchpad
script, and do not add a `tests/` directory.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs.
- Parameterised queries only: `?` placeholders, never f-strings or string
  concatenation to add or remove `WHERE` clauses.
- Passwords hashed with werkzeug. This step does no password handling.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- All SQL lives in `database/db.py`. `app.py` only parses input, calls the
  helpers and shapes the results.
- Every expense query must still filter by `user_id`.
- Validate dates with `date.fromisoformat()` before they reach SQL. Never pass
  raw `request.args` strings to the db layer.
- Both bounds are inclusive. A single-day range (`start == end`) shows that
  day's expenses.
- Compute "today" with `date.today()` at request time, never at import time.
- No JavaScript is required: the presets are links and the custom range is a
  plain GET form. If any JS is added, it must be vanilla and go in
  `static/js/main.js`.
- Use `url_for()` for every internal link, including the preset links and the
  form action.
- Category percentages still use the largest-remainder method over the filtered
  totals, so they add up to exactly 100 whenever the range has expenses.
- Do not implement `/expenses/add`, `/expenses/<id>/edit` or
  `/expenses/<id>/delete`. Those are steps 07–09.

## Out of scope
- Filtering by category, amount or description, and text search
- Pagination of the transactions table
- Remembering the last filter in the session
- Charts or period-over-period comparisons

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors.
- [ ] Visiting `/profile` while signed out redirects to `/login`. So does
      visiting `/profile?start=2026-01-01`.
- [ ] Signed in as `demo@spendly.com` / `demo123`, `/profile` with no
      parameters shows the same all-time figures as before this step, and
      "All time" is the active preset.
- [ ] The page shows a filter bar with All time, This month, Last 30 days,
      Last 3 months and Last 6 months links, and a "[start] to [end]" date form
      with no visible labels.
- [ ] "Last 3 months" / "Last 6 months" filter from the same day 3 / 6 calendar
      months ago to today (31 May → 28 Feb), with matching active state and hint.
- [ ] Clicking "This month":
  - goes to `/profile?start=<1st of month>&end=<today>`
  - marks "This month" as active
  - changes the stat hints to "This month"
  - makes the total, count, top category, transactions and categories cover
    only this month's expenses
- [ ] Clicking "Last 30 days" filters to the last 30 days, today included.
- [ ] A custom range that covers only some of the demo expenses shows:
  - a lower total and count that match a manual `SUM` / `COUNT` over that range
    in SQLite
  - only those transactions
  - category percentages that still add up to exactly 100
- [ ] A single-day range (`start == end`) on a day with an expense shows only
      that day's expenses.
- [ ] A range with no expenses shows `₹0.00`, 0 transactions, "—" for top
      category, and "No expenses in this period." in both panels, with no
      server error.
- [ ] With `start` later than `end`, the page shows the inline error message and
      all-time data, and the inputs keep the entered values.
- [ ] `/profile?start=garbage&end=2026-13-45` loads without an error and shows
      all-time data.
- [ ] Only `start` filters from that date onward. Only `end` filters up to that
      date. The stat hints read "From …" and "Until …".
- [ ] "Clear" appears only when a filter is active, and returns to `/profile`.
- [ ] The user card (name, email, member since) is the same under every filter.
- [ ] Expenses of another user never appear under any filter.
- [ ] `app.py` contains no SQL (`grep -nE "SELECT|INSERT|execute\(" app.py`
      returns nothing).
- [ ] `database/db.py` has no f-strings or `%`/`+` string building in SQL.
- [ ] `profile.css` still contains no hex colour values.
- [ ] Under 640px the filter bar stacks cleanly, with no horizontal page scroll.
