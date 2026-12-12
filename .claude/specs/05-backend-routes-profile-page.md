# Spec: Backend Routes for Profile Page

## Overview
Step 04 built the `/profile` page with data hard-coded in `placeholder_profile()`.
This step connects the page to the database, so each signed-in user sees their
own name, email, sign-up date, totals, recent expenses and category breakdown,
read from the `users` and `expenses` tables. All SQL goes in new read-only
helpers in `database/db.py`. In `app.py`, `profile()` stays a thin route: it
loads the data, shapes it into the dict the template already expects, and
renders it. The template keeps its structure. It only gains empty states for a
user with no expenses yet, and its "This month" labels change to "All time" to
match the all-time figures. After this step the page shows real data, ready for
the add, edit and delete steps (07–09) to change it.

## Depends on
- Step 01 — Database setup (`users` and `expenses` tables, seeded demo user and
  8 expenses)
- Step 03 — Login and Logout (`session["user_id"]` is set on sign-in)
- Step 04 — Profile Page Design (`templates/profile.html`, `static/css/profile.css`,
  and the data shape `profile()` passes to the template)

## Routes
No new routes.

- `GET /profile` (changed) — renders `profile.html` with the signed-in user's
  real data instead of placeholder data — logged-in (guests are redirected to
  `/login`)

## Database changes
No database changes. The existing columns cover everything:
- `users`: `name`, `email`, `created_at`
- `expenses`: `user_id`, `amount`, `category`, `date`, `description`

New read-only query helpers in `database/db.py`:

| Function | Returns |
|---|---|
| `get_user_by_id(user_id)` | `id`, `name`, `email`, `created_at` row, or `None` |
| `get_expense_summary(user_id)` | One row: `total_spent` (`COALESCE(SUM(amount), 0)`) and `transaction_count` (`COUNT(*)`) |
| `get_recent_expenses(user_id, limit=10)` | `date`, `description`, `category`, `amount` rows, `ORDER BY date DESC, id DESC LIMIT ?` |
| `get_category_totals(user_id)` | `category`, `amount` (`SUM`) rows, `GROUP BY category ORDER BY amount DESC, category ASC` |

Every query filters with `WHERE user_id = ?`. Follow the existing pattern:
`with closing(get_db()) as conn:`, parameterised queries, and rows returned as
`sqlite3.Row`.

## Templates
- **Create:** none
- **Modify:** `templates/profile.html`
  - Empty states for a user with no expenses:
    - **Recent transactions:** replace the table with a short message ("No
      expenses yet."). An "Add expense" link to `url_for('add_expense')` is
      optional.
    - **Spending by category:** show a short message in place of the list.
    - **Top category stat card:** show "—". Its hint must not reference
      `top.amount` or `top.pct` when there are no categories. At the moment
      `{% set top = categories|first %}` would fail on an empty list.
  - Change the stat-card hints from "This month" to "All time"
  - Keep everything else as it is: the class names, the `inr()` macro, and the
    `.isoformat()` / `.strftime()` calls on dates

## Files to change
- `database/db.py`: add the four query helpers listed above
- `app.py`
  - Delete `placeholder_profile()` and drop the `date` import if nothing else
    uses it
  - Add a helper, e.g. `build_profile(user_id)`, that calls the db helpers and
    returns the dict `profile.html` expects:
    - `user`: `name`, `email`, and `member_since` as a `datetime.date` parsed
      from `created_at`
    - `stats`: `total_spent`, `transaction_count`, `top_category`
    - `transactions`: each one with `date` as a `datetime.date`
    - `categories`: each one with `name`, `amount` and an integer `pct`
  - `profile()`:
    - Guest check: unchanged
    - Load the data with `build_profile(session["user_id"])`
    - If the user row no longer exists (a stale session), clear the session and
      redirect to `url_for('login')`
    - Render the template
- `templates/profile.html`: the empty states and label changes above
- `static/css/profile.css`: a small `.profile-empty` style for the empty-state
  messages, using existing CSS variables only

## Files to create
None. Per project convention, verify manually or with a throwaway script; do not
add a `tests/` directory.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only (`?` placeholders, never f-strings in SQL)
- Passwords hashed with werkzeug (no password handling in this step)
- Use CSS variables. Never hardcode hex values
- All templates extend `base.html`
- All SQL lives in `database/db.py`. `app.py` only calls the helpers and shapes
  their results
- Every expense query must filter by `user_id`. One user must never see another
  user's expenses
- Do aggregation in SQL (`SUM`, `COUNT`, `GROUP BY`), not by loading every row
  into Python
- Dates:
  - `expenses.date` is ISO `YYYY-MM-DD` text: use `date.fromisoformat()`
  - `users.created_at` is `YYYY-MM-DD HH:MM:SS`: take the date part
  - The template needs real `date` objects, not strings
- Amounts:
  - Round money to 2 decimals (`round(x, 2)`) after SQL `SUM` to avoid float
    noise like `2199.0000000001`
  - Keep amounts as numbers: the template's `inr()` macro formats them as INR
- Category percentages:
  - Integers that add up to exactly 100 when there is at least one expense. Use
    the largest-remainder method: floor each share, then hand out the leftover
    points by largest remainder.
  - The bars and the "% of spend" hint depend on this.
- `top_category` is the first row of `get_category_totals()`; ties are broken
  alphabetically by the `ORDER BY`. With no expenses it is `None`, which the
  template shows as "—".
- Show up to 10 recent transactions, newest first. The panel's "Last N" meta
  shows the number actually shown.
- Use `url_for()` for every internal link and redirect
- Do not implement `/expenses/add`, `/expenses/<id>/edit` or
  `/expenses/<id>/delete`. Those are steps 07–09.

## Out of scope
- Date-range filters (this month, last 30 days), pagination and search
- Adding, editing or deleting expenses
- Editing the profile or changing the password
- A reusable `login_required` decorator

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors
- [ ] Visiting `/profile` while signed out redirects to `/login`
- [ ] Signing in as `demo@spendly.com` / `demo123` shows:
  - email `demo@spendly.com`
  - "Member since" the month the database was seeded
  - total spent `₹6,189.00` and 8 transactions, matching the seeded expenses
- [ ] The demo user's top category is Shopping (`₹2,199.00`), and the category
      breakdown lists all 7 seed categories, largest first. Food shows
      `₹1,090.00`, because the two Food rows (250 + 840) are combined into one.
- [ ] The recent-transactions table shows the demo user's expenses newest first,
      and every row matches a row in the `expenses` table
- [ ] The category percentages on the page add up to exactly 100, and the bar
      widths match them
- [ ] After `/seed-expense <demo_user_id> 20 3`, reloading `/profile` shows the
      higher total and count, and only the 10 newest transactions
- [ ] A newly registered user with no expenses sees:
  - their own name, email and initials
  - `₹0.00` spent and 0 transactions
  - "—" for top category
  - the empty-state messages in both panels, with no server error
- [ ] Expenses added for one user (e.g. with `/seed-user` and `/seed-expense`)
      never appear on another user's profile
- [ ] Deleting the signed-in user's row from `users` and reloading `/profile`
      clears the session and redirects to `/login` instead of erroring
- [ ] The stat-card hints read "All time"
- [ ] `placeholder_profile` no longer appears in `app.py`
      (`grep -n placeholder_profile app.py` returns nothing)
- [ ] `app.py` contains no SQL (`grep -nE "SELECT|INSERT|execute\(" app.py`
      returns nothing)
- [ ] `profile.css` still contains no hex colour values
- [ ] The landing, register, login, terms and privacy pages still work unchanged
