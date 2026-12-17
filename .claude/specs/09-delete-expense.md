# Spec: Delete Expense

## Overview
Since step 08, users can fix a wrong expense but can't remove one they
recorded by mistake or twice. This step replaces the `/expenses/<id>/delete`
stub, the last placeholder route in `app.py`, with a two-step delete flow
that needs no JavaScript. A signed-in user clicks "Delete" on a row in the
profile page's recent transactions. That opens a confirmation page showing
the expense's amount, category, date and description. A POST from that page
deletes the row and redirects to `/profile` with a confirmation. A GET never
deletes anything, so link prefetching, crawlers or a mistyped URL can't remove
data. As in step 08, a user can only see or delete their own expenses: any
other id returns 404.

## Depends on
- Step 01: Database setup. Supplies the `expenses` table and `get_db()` with
  `PRAGMA foreign_keys = ON`.
- Step 03: Login and Logout. Supplies `session["user_id"]`.
- Steps 04–06: Profile page, its backend and the date filter. The Delete links
  live in the recent-transactions table.
- Step 07: Add expense. Supplies `expense-form.css` and the `auth-*` page
  layout reused by the confirmation page.
- Step 08: Edit expense. Supplies `get_expense(expense_id, user_id)`, the `id`
  in `load_recent_transactions()` and the per-row actions column.

## Routes
- `GET /expenses/<int:id>/delete` — renders a confirmation page with the
  expense's details, a "Delete expense" button (a POST form) and a "Cancel"
  link back to `/profile` — logged-in, owner only
- `POST /expenses/<int:id>/delete` — deletes the expense and redirects to
  `/profile` with a flash message ("Expense deleted.") — logged-in, owner only

Both replace the existing stub `delete_expense(id)` in `app.py` (same endpoint
name, add `methods=["GET", "POST"]`). Guests are redirected to `/login` via
`redirect_if_guest()`. If the expense doesn't exist or belongs to another
user, call `abort(404)`, for GET and POST alike. Never reveal whether the id
exists.

## Database changes
No schema changes. No other table references `expenses`, so deleting a row
has no foreign-key side effects.

New helper in `database/db.py`:

| Function | Behaviour |
|---|---|
| `delete_expense(expense_id, user_id)` | New. `DELETE FROM expenses WHERE id = ? AND user_id = ?`. Returns `True` if a row was deleted (`rowcount == 1`), else `False`. |

The confirmation page reuses `get_expense()` from step 08 unchanged. The
ownership check is in the SQL (`AND user_id = ?`), not in Python after the
fetch.

Name clash: the route function in `app.py` is also called `delete_expense`.
Import the DB helper under an alias
(`from database.db import delete_expense as db_delete_expense`) so the
endpoint name `delete_expense`, used by `url_for()`, stays the same.

## Templates
- **Create:**
  - `templates/delete_expense.html`: extends `base.html` and loads
    `css/expense-form.css` in `{% block head %}`. Same layout as
    `edit_expense.html`:
    - Heading "Delete expense" and a subtitle saying this can't be undone.
    - A summary of the expense: amount as INR (₹, 2 dp), category, date
      (`%d %b %Y`) and description. A missing description shows "—", never
      "None".
    - `<form method="post" action="{{ url_for('delete_expense', id=expense_id) }}">`
      with no fields, only a danger-styled "Delete expense" submit button.
    - A "Cancel" link to `url_for('profile')`.
- **Modify:**
  - `templates/profile.html`: in the recent-transactions actions column, add
    a "Delete" link to `url_for('delete_expense', id=t.id)` next to "Edit".
    Give it an accessible name that identifies the row, the same way as Edit:
    `aria-label="Delete {{ t.description or t.category }} on {{ date }}"`.

## Files to change
- `app.py`:
  - Import `delete_expense as db_delete_expense` from `database.db`.
  - Replace the `delete_expense` stub with the GET/POST route above:
    - Look up the expense with `get_expense(id, user_id)` first and
      `abort(404)` if it is `None`.
    - On POST, call `db_delete_expense(id, user_id)`. If it returns `False`
      (deleted in another tab in between), also `abort(404)`.
    - Then `flash("Expense deleted.")` and `redirect(url_for("profile"))`.
    - On GET, render `delete_expense.html` with the expense and `expense_id`.
  - Remove the "Placeholder routes" comment block, since no stubs remain.
- `database/db.py`: add `delete_expense()`.
- `templates/profile.html`: the per-row Delete link.
- `static/css/profile.css`: space the Edit and Delete links in the actions
  column and give Delete a danger colour on hover/focus. Update the
  "Delete joins in step 09" comment. Keep it compact, with no horizontal
  scroll under 640px.
- `static/css/expense-form.css`: a danger button style (`--danger`,
  `--danger-light`) and the expense summary list on the confirmation page.
- `CLAUDE.md`: in "Stub routes", state that there are no stub routes left.

## Files to create
- `templates/delete_expense.html`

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
- All SQL lives in `database/db.py`. `app.py` only fetches, calls
  `db_delete_expense()` and redirects.
- Deletion happens only on POST. A GET request must never change data.
- `user_id` always comes from `session["user_id"]`, never from the form or the
  URL. The form has no hidden `id` or `user_id` field: the expense id comes
  from the URL only.
- Ownership:
  - Every read and delete is scoped with `WHERE id = ? AND user_id = ?`.
  - A missing or foreign expense gets `abort(404)`, never a 403 or a redirect,
    so ids can't be probed.
- Use the Post/Redirect/Get pattern: on success `flash("Expense deleted.")`
  and then `redirect(url_for("profile"))`.
- Use `url_for()` for every internal link and for the form action.
- Currency is INR (₹).
- No JavaScript is required: no `confirm()` dialog, the confirmation page
  replaces it. If any JS is added, it must be vanilla and go in
  `static/js/main.js`.
- Never return a raw string from the route: always render a template, redirect
  or abort.

## Out of scope
- Undo, soft delete or a trash bin
- Bulk delete
- Deleting expenses outside the 10 shown in recent transactions (no full
  expense list yet). The delete URL itself works for any expense the user owns.
- CSRF tokens (no new packages). Cross-site POSTs are already mitigated by
  `SESSION_COOKIE_SAMESITE = "Lax"`.

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors.
- [ ] Visiting `/expenses/1/delete` while signed out redirects to `/login`. So
      does a POST to it, and the row is still in SQLite.
- [ ] Signed in as `demo@spendly.com` / `demo123`, every row in the profile's
      recent transactions has both an "Edit" and a "Delete" link.
- [ ] Clicking "Delete" opens a page that extends the base layout, with the
      heading "Delete expense" and the expense's amount (e.g. `₹250.00`),
      category, date and description.
- [ ] For an expense with no description, the confirmation page shows "—",
      not "None".
- [ ] Opening the confirmation page (GET) does not delete the row.
- [ ] "Cancel" returns to `/profile` and the expense is still there.
- [ ] Clicking "Delete expense":
  - redirects to `/profile`
  - shows "Expense deleted."
  - removes the row from recent transactions and from SQLite
  - lowers the transaction count by 1 and the total spent by the amount
  - updates the category breakdown and top category accordingly
- [ ] Deleting the only expense in a category removes that category from the
      breakdown.
- [ ] Refreshing after a successful delete does not resubmit (PRG).
- [ ] After a delete, GET and POST to that expense's delete and edit URLs
      return 404.
- [ ] `/expenses/99999/delete` (a missing id) returns 404 for GET and POST.
- [ ] Signed in as a second user, GET and POST to the demo user's expense
      delete URL return 404, and the demo user's row is unchanged.
- [ ] `/expenses/add` and `/expenses/<id>/edit` still work as before.
- [ ] `app.py` contains no SQL
      (`grep -nE "SELECT|INSERT|UPDATE|DELETE|execute\(" app.py` returns
      nothing) and no "coming in Step" string.
- [ ] `profile.css` and `expense-form.css` contain no hex colour values.
- [ ] Under 640px the profile table with Edit and Delete links and the
      confirmation page fit the screen with no horizontal page scroll.
