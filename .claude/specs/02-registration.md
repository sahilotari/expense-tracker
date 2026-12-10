# Spec: Registration

## Overview
Make the existing sign-up form create real accounts. `GET /register` already
renders the form, but submitting it returns 405 because there is no `POST`
handler. This step adds server-side validation, stores the new user with a
hashed password, and sends them to the sign-in page with a success message. It
follows the database setup (Step 01) and provides the accounts that login and
the other logged-in features will rely on.

## Depends on
- Step 01 — Database setup (`users` table, `get_db()`, `init_db()`)

## Routes
- `GET /register` — render the registration form (already implemented) — public
- `POST /register` — validate input, create the user, redirect to `/login` — public

## Database changes
No schema changes. The `users` table in `database/db.py` already has `name`,
`email` (`UNIQUE NOT NULL`), `password_hash` and `created_at`.

One new helper in `database/db.py`:

- `create_user(name, email, password)`
  - Hashes the password with `method="pbkdf2:sha256"` and inserts the row
  - Returns the new user's `id`
  - Returns `None` if the email is already registered (catch
    `sqlite3.IntegrityError`)
  - Closes its connection, using the same
    `with closing(get_db()) as conn, conn:` pattern as the existing functions

## Templates
- **Create:** none
- **Modify:**
  - `templates/register.html`
    - Form action becomes `url_for('register')`
    - Add `minlength="8"` to the password input
    - Refill `name` and `email` after a validation error (never the password)
  - `templates/login.html`
    - Show flashed success messages above the form
    - Form action becomes `url_for('login')`

## Files to change
- `app.py` — accept `GET` and `POST` on `/register`, set `SECRET_KEY`, add the
  Flask imports needed
- `database/db.py` — add `create_user()`
- `templates/register.html` — see above
- `templates/login.html` — see above
- `static/css/style.css` — add `.auth-success` next to `.auth-error`
- `CLAUDE.md` — add `POST /register` to the route table

## Files to create
None.

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug, always with `method="pbkdf2:sha256"`
- Use CSS variables — never hardcode hex values. Style `.auth-success` with
  `--accent` and `--accent-light`; do not copy the hex border in `.auth-error`
- All templates extend `base.html`
- No DB logic in `app.py`; the route only reads the form, validates, calls
  `create_user()` and responds
- Use `url_for()` for every internal link, form action and redirect
- Input handling:
  - Strip `name` and `email`; lowercase `email` before storing it, because the
    `UNIQUE` constraint is case-sensitive
  - Do not strip or alter the password
- Server-side validation (do not rely on browser attributes), in this order:

  | Condition | Error message |
  |---|---|
  | Any field empty | All fields are required. |
  | Password shorter than 8 characters | Password must be at least 8 characters. |
  | Email already registered | An account with that email already exists. |

- A validation error re-renders `register.html` with `error` (status 200); it
  does not use `abort()`
- On success, `flash("Account created. Please sign in.")` and redirect to
  `url_for('login')`
- `SECRET_KEY` comes from the `SECRET_KEY` environment variable, with a clearly
  named development-only fallback. Do not add `python-dotenv`

## Out of scope
- Logging in, sessions and automatic sign-in after registration
- `POST /login` (submitting the sign-in form will still return 405)
- CSRF protection, email verification and password confirmation

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors
- [ ] `GET /register` shows the form
- [ ] Submitting valid details redirects to `/login` and shows "Account created.
      Please sign in."
- [ ] The success message is gone after reloading `/login`
- [ ] The new row in `users` has a lowercase email and a `password_hash` that
      starts with `pbkdf2:sha256`
- [ ] Registering `DEMO@spendly.com` shows "An account with that email already
      exists." and adds no row
- [ ] A password under 8 characters, posted without browser validation (for
      example with `curl`), shows the length error and adds no row
- [ ] A name made only of spaces shows "All fields are required." and adds no row
- [ ] After an error, name and email stay filled in and the password is empty
- [ ] The landing, login, terms and privacy pages still load
