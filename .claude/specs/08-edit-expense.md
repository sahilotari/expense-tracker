# Spec: Edit Expense

## Overview
Since step 07, users can record expenses, but a mistake (wrong amount, wrong
category, a typo in the description) can't be fixed. This step replaces the
`/expenses/<id>/edit` stub with a real edit form. A signed-in user clicks
"Edit" on a row in the profile page's recent transactions. That opens the
same form as "Add expense", pre-filled with the saved values. On submit the
input goes through the same server-side validation as step 07, the row is
updated, and the user is redirected to `/profile` with a confirmation. A user
can only view or edit their own expenses: any other id returns 404. Step 09
(delete) will reuse the per-row actions added here.

## Depends on
- Step 01: Database setup. Supplies the `expenses` table and `get_db()` with
  `PRAGMA foreign_keys = ON`.
- Step 03: Login and Logout. Supplies `session["user_id"]`.
- Steps 04–06: Profile page, its backend and the date filter. The edit links
  live in the recent-transactions table.
- Step 07: Add expense. Supplies `CATEGORIES`, `validate_expense()`,
  `expense-form.css` and the form markup that this step reuses.

## Routes
- `GET /expenses/<int:id>/edit` — renders the edit form pre-filled with the
  expense's saved values — logged-in, owner only
- `POST /expenses/<int:id>/edit` — validates the form, updates the expense and
  redirects to `/profile` with a flash message ("Expense updated."); on a
  validation error it re-renders the form with the error and the entered
  values — logged-in, owner only

Both replace the existing stub `edit_expense(id)` in `app.py` (same endpoint
name, add `methods=["GET", "POST"]`). Guests are redirected to `/login` via
`redirect_if_guest()`. If the expense doesn't exist or belongs to another
user, call `abort(404)`, for GET and POST alike. Never reveal whether the id
exists.

## Database changes
No schema changes. The existing `expenses` table already has every column
needed.

New and changed helpers in `database/db.py`:

| Function | Behaviour |
|---|---|
| `get_expense(expense_id, user_id)` | New. `SELECT id, amount, category, date, description FROM expenses WHERE id = ? AND user_id = ?`. Returns the row, or `None` if it is missing or not owned by the user. |
| `update_expense(expense_id, user_id, amount, category, expense_date, description)` | New. `UPDATE expenses SET amount = ?, category = ?, date = ?, description = ? WHERE id = ? AND user_id = ?`. Returns `True` if a row was updated (`rowcount == 1`), else `False`. Its keyword names match `create_expense()`, so `**cleaned` from `validate_expense()` can be passed straight in. |
| `get_recent_expenses(...)` | Changed. Also select `id`, so the profile table can link each row to its edit page. |

The ownership check is in the SQL (`AND user_id = ?`), not in Python after
the fetch.

## Templates
- **Create:**
  - `templates/_expense_form.html`: a partial holding the shared form fields
    (amount, category, date, description), moved out of `add_expense.html`
    unchanged. It reads `form`, `categories`, `today`, `amount_max` and
    `description_max` from the including template's context.
  - `templates/edit_expense.html`: extends `base.html` and loads
    `css/expense-form.css` in `{% block head %}`. Same layout as
    `add_expense.html`:
    - Heading "Edit expense" and a short subtitle.
    - `<form method="post" action="{{ url_for('edit_expense', id=expense_id) }}">`
      that includes `_expense_form.html`.
    - A primary "Save changes" button and a "Cancel" link to
      `url_for('profile')`.
    - An inline error above the form when validation fails. The fields keep
      the values the user entered, not the saved ones.
- **Modify:**
  - `templates/add_expense.html`: replace the inlined fields with
    `{% include "_expense_form.html" %}`. Its rendered HTML and behaviour stay
    the same.
  - `templates/profile.html`: in the recent-transactions table, add a last
    column (visually hidden header "Actions") with an "Edit" link to
    `url_for('edit_expense', id=t.id)` on each row. Give the link an
    accessible name that identifies the row, e.g.
    `aria-label="Edit {{ t.description or t.category }} on {{ date }}"`.

## Files to change
- `app.py`:
  - Import `get_expense` and `update_expense` from `database.db`, and `abort`
    from `flask`.
  - `load_recent_transactions()`: include `"id": row["id"]` in each dict.
  - A helper `expense_form_values(row)` that turns a DB row into the form dict
    the template expects: amount as a plain 2-dp string such as `"349.50"`,
    category, ISO date, and description with `None` shown as `""`.
  - Replace the `edit_expense` stub with the GET/POST route above. Reuse
    `validate_expense(form, today)` unchanged.
  - Update the "Stub routes" comment block so only delete remains a
    placeholder.
- `database/db.py`: add `get_expense()` and `update_expense()`, and select
  `id` in `get_recent_expenses()`.
- `templates/add_expense.html`: use the shared partial.
- `templates/profile.html`: the per-row Edit link.
- `static/css/profile.css`: style the actions column and the Edit link. Keep
  it compact, with no horizontal scroll under 640px.
- `CLAUDE.md`: in "Stub routes", drop `/expenses/<id>/edit` from the list of
  stubs.

## Files to create
- `templates/_expense_form.html`
- `templates/edit_expense.html`

`static/css/expense-form.css` is reused as-is. Add rules there only if the
edit page needs something the add page doesn't.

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
- All templates extend `base.html`. The `_expense_form.html` partial is
  included, not rendered on its own.
- All SQL lives in `database/db.py`. `app.py` only fetches, validates, calls
  `update_expense()` and redirects.
- `user_id` always comes from `session["user_id"]`, never from the form or the
  URL. The form has no hidden `id` or `user_id` field: the expense id comes
  from the URL only.
- Ownership:
  - Every read and write is scoped with `WHERE id = ? AND user_id = ?`.
  - A missing or foreign expense gets `abort(404)`, never a 403 or a redirect,
    so ids can't be probed.
  - If `update_expense()` returns `False` (the row was deleted mid-edit), also
    `abort(404)`.
- Validation is identical to step 07: reuse `validate_expense()` and don't
  duplicate its rules. The amount, category, date (not in the future) and
  description limits all still apply.
- Compute "today" with `date.today()` at request time.
- Use the Post/Redirect/Get pattern: on success `flash("Expense updated.")`
  and then `redirect(url_for("profile"))`.
- Use `url_for()` for every internal link and for the form action.
- Currency is INR (₹).
- No JavaScript is required. If any is added, it must be vanilla and go in
  `static/js/main.js`.
- Do not implement `/expenses/<id>/delete`. That is step 09.

## Out of scope
- Deleting expenses (step 09)
- Editing expenses outside the 10 shown in recent transactions (no full
  expense list yet). The edit URL itself works for any expense the user owns.
- Edit history or audit log
- Inline (in-table) editing

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors.
- [ ] Visiting `/expenses/1/edit` while signed out redirects to `/login`. So
      does a POST to it.
- [ ] Signed in as `demo@spendly.com` / `demo123`, every row in the profile's
      recent transactions has an "Edit" link.
- [ ] Clicking "Edit" opens a form that extends the base layout. It shows the
      expense's saved amount (e.g. `250.00`), category, date and description,
      and its heading is "Edit expense".
- [ ] For an expense with no description, the description field is empty
      (not "None").
- [ ] Changing the amount (e.g. ₹250 → ₹300), category and description and
      then saving does the following:
  - redirects to `/profile`
  - shows "Expense updated."
  - shows the new values in the row
  - updates the total spent, the category breakdown and the top category
    accordingly
  - keeps the transaction count unchanged
- [ ] Clearing the description and saving stores `NULL` in SQLite.
- [ ] Changing the date moves the expense to the matching date-filter range on
      `/profile`.
- [ ] Each of these re-renders the edit form with an inline error, keeps the
      entered values and leaves the row unchanged in SQLite:
  - an empty amount, `0`, `-5`, `abc` or `12.345`
  - a category not in the list (sent by editing the request)
  - an empty, invalid or future date
  - a description over 200 characters
- [ ] `/expenses/99999/edit` (a missing id) returns 404 for GET and POST.
- [ ] Signed in as a second user, GET and POST to the demo user's expense
      edit URL return 404, and the demo user's row is unchanged.
- [ ] Refreshing after a successful save does not resubmit (PRG).
- [ ] `/expenses/add` still works exactly as before (same fields, defaults
      and validation), now using the shared partial.
- [ ] `/expenses/<id>/delete` is still a stub.
- [ ] `app.py` contains no SQL (`grep -nE "SELECT|INSERT|UPDATE|execute\(" app.py`
      returns nothing).
- [ ] `profile.css` and `expense-form.css` contain no hex colour values.
- [ ] Under 640px the profile table with its Edit column and the edit form
      fit the screen with no horizontal page scroll.
