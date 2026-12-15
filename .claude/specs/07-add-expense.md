# Spec: Add Expense

## Overview
Spendly can show a user's spending, but the only expenses in the database are
the seeded demo rows: there is no way to record a new one. This step replaces
the `/expenses/add` stub with a real form. A signed-in user enters an amount
(INR), picks a category, chooses a date (default today) and can add a short
description. The expense is validated on the server, saved to the `expenses`
table under the user's id, and the user is redirected to `/profile` with a
confirmation message. The new expense then appears in the stats, the recent
transactions and the category breakdown. Steps 08 (edit) and 09 (delete) build
on this form and its validation.

## Depends on
- Step 01: Database setup. Supplies the `expenses` table and `get_db()` with
  `PRAGMA foreign_keys = ON`.
- Step 03: Login and Logout. Supplies `session["user_id"]`.
- Steps 04–06: Profile page, its backend and the date filter. New expenses
  must show up there.

## Routes
- `GET /expenses/add` — renders the add-expense form, with the date pre-filled
  to today — logged-in
- `POST /expenses/add` — validates the form, inserts the expense and
  redirects to `/profile` with a flash message ("Expense added."); on a
  validation error it re-renders the form with the error and the entered
  values — logged-in

Both replace the existing stub `add_expense()` in `app.py` (same endpoint
name, `methods=["GET", "POST"]`). Guests are redirected to `/login`, as on
`/profile`.

## Database changes
No database changes. The existing `expenses` table already has every column
needed (`user_id`, `amount`, `category`, `date`, `description`).

New helper in `database/db.py`:

| Function | Behaviour |
|---|---|
| `create_expense(user_id, amount, category, expense_date, description)` | `INSERT` one row with `?` placeholders, return the new id. `description` may be `None`. |

## Templates
- **Create:** `templates/add_expense.html`, extends `base.html` and loads
  `css/expense-form.css` in `{% block head %}`:
  - Page heading "Add expense" and a short subtitle.
  - `<form method="post" action="{{ url_for('add_expense') }}">` with:
    - **Amount**: `<input type="number" name="amount" step="0.01" min="0.01" required>`,
      with a visible ₹ prefix
    - **Category**: `<select name="category" required>` with the options from
      the `CATEGORIES` list passed by the route
    - **Date**: `<input type="date" name="date" required>`, default today,
      `max` set to today
    - **Description**: `<input type="text" name="description" maxlength="200">`,
      optional
    - A primary "Add expense" button and a "Cancel" link to `url_for('profile')`
  - Every input has a visible `<label for=…>`.
  - An inline error message above the form when validation fails. The fields
    keep the values the user entered.
- **Modify:** `templates/profile.html`
  - Add an "Add expense" button (`url_for('add_expense')`) near the top of
    the page, e.g. in the recent-transactions panel header.
  - Render flashed messages (e.g. "Expense added.") at the top of the page,
    using the same pattern as `login.html`.

## Files to change
- `app.py`:
  - A `CATEGORIES` constant: `["Food", "Transport", "Bills", "Health",
    "Shopping", "Entertainment", "Other"]`. These match the seed data and the
    `profile-cat--*` CSS classes.
  - A helper `validate_expense(form, today)` that returns
    `(cleaned_values, error)`. It does all parsing and checks, so the route
    stays thin.
  - Replace the `add_expense` stub with the GET/POST route described above.
  - Import `create_expense` from `database.db`.
- `database/db.py`: add `create_expense()`.
- `templates/profile.html`: the "Add expense" button and flash messages.
- `static/css/profile.css`: style the button's placement and the flash
  message, if `style.css` doesn't cover them already.

## Files to create
- `templates/add_expense.html`
- `static/css/expense-form.css`: form layout, the ₹ prefix, the error message
  and responsive behaviour. Name it generically, because step 08's edit form
  will reuse it.

Per project convention, verify manually or with a throwaway scratchpad script,
and do not add a `tests/` directory.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs.
- Parameterised queries only: `?` placeholders, never f-strings or string
  building in SQL.
- Passwords hashed with werkzeug. This step does no password handling.
- Use CSS variables. Never hardcode hex values.
- All templates extend `base.html`.
- All SQL lives in `database/db.py`. `app.py` only validates input, calls
  `create_expense()` and redirects.
- `user_id` always comes from `session["user_id"]`, never from the form.
- Server-side validation is required, whatever the HTML attributes say:
  - **Amount**: required, a number, greater than 0, at most 10,000,000, and at
    most 2 decimal places. Reject `nan` and `inf`. Store it rounded to 2
    decimal places.
  - **Category**: required, and exactly one of `CATEGORIES`. Anything else is
    rejected.
  - **Date**: required, a valid ISO `YYYY-MM-DD` (`date.fromisoformat()`), and
    not later than today. Store it as an ISO string.
  - **Description**: optional, whitespace stripped, at most 200 characters.
    Store an empty value as `NULL`.
  - Show only the first error, using short messages such as "Enter an amount
    greater than 0."
- Compute "today" with `date.today()` at request time, never at import time.
- Use the Post/Redirect/Get pattern: on success `flash()` and then
  `redirect(url_for("profile"))`. Never render the template on a successful
  POST.
- Use `url_for()` for every internal link and for the form action.
- Currency is INR (₹), as elsewhere in the app.
- No JavaScript is required. If any is added, it must be vanilla and go in
  `static/js/main.js`.
- Do not implement `/expenses/<id>/edit` or `/expenses/<id>/delete`. Those are
  steps 08 and 09.

## Out of scope
- Editing and deleting expenses (steps 08 and 09)
- Custom or user-defined categories
- Recurring expenses, receipts and attachments
- Currencies other than INR

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors.
- [ ] Visiting `/expenses/add` while signed out redirects to `/login`. So does
      a POST to it.
- [ ] Signed in as `demo@spendly.com` / `demo123`, `/expenses/add` shows the
      form. It extends the base layout, the date is today and the category
      dropdown lists exactly the 7 categories.
- [ ] The profile page has an "Add expense" button that opens the form.
- [ ] Submitting a valid expense (e.g. ₹349.50, Food, today, "Dinner") does
      the following:
  - redirects to `/profile`
  - shows "Expense added."
  - lists the expense at the top of the recent transactions
  - raises the total spent by ₹349.50 and the transaction count by 1
  - updates the Food percentage in the category breakdown
- [ ] Submitting without a description saves the expense, and its row in
      SQLite has `description` set to `NULL`.
- [ ] Each of these re-renders the form with an inline error, keeps the
      entered values and inserts no row:
  - an empty amount, `0`, `-5`, `abc` or `12.345`
  - a missing category, or a category not in the list (sent by editing the
    request)
  - an empty date, an invalid date, or a date in the future
  - a description longer than 200 characters
- [ ] Refreshing the page after a successful add does not resubmit the form
      (PRG).
- [ ] A new expense belongs to the signed-in user only. Signed in as a second
      user, it does not appear on their profile.
- [ ] An expense with a past date shows up under the matching date filter on
      `/profile` and not under ranges that exclude it.
- [ ] `/expenses/<id>/edit` and `/expenses/<id>/delete` are still stubs.
- [ ] `app.py` contains no SQL (`grep -nE "SELECT|INSERT|execute\(" app.py`
      returns nothing).
- [ ] `expense-form.css` contains no hex colour values.
- [ ] Under 640px the form fits the screen with no horizontal scroll.
