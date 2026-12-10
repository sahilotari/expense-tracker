# Spec: Login and Logout

## Overview
Make the existing sign-in form log users in, and make `/logout` end the
session. `GET /login` already renders the form, but submitting it returns 405
because there is no `POST` handler, and `/logout` is still a raw-string stub.
This step checks the email and password against the `users` table, stores the
signed-in user in Flask's cookie-based `session`, updates the navbar to reflect
whether someone is signed in, and adds a sign-out flow. It builds on the
accounts created in Step 02, and the session it sets up is what the profile page
(Step 04) and the expense routes (Steps 07–09) will use to know who the user is.

## Depends on
- Step 01 — Database setup (`users` table, `get_db()`)
- Step 02 — Registration (`create_user()`, `SECRET_KEY`, flash messages on
  `login.html`, `.auth-success` style)

## Routes
- `GET /login` — render the sign-in form (already implemented) — public
- `POST /login` — check the email and password, start the session, redirect to
  `/profile` — public
- `GET /logout` — clear the session, flash a message, redirect to `/login` —
  public (works whether or not anyone is signed in)

Changed behaviour on existing routes:
- `GET` and `POST` on `/login` and `/register` become guest-only: a signed-in
  user is redirected to `/profile` instead

## Database changes
No schema changes. The `users` table already has `id`, `name`, `email` and
`password_hash`.

One new helper in `database/db.py`:

- `get_user_by_email(email)`
  - Runs `SELECT id, name, email, password_hash FROM users WHERE email = ?`
  - Returns the `sqlite3.Row`, or `None` if there is no such user
  - Closes its connection, using the same `with closing(get_db()) as conn:`
    pattern as the existing functions

Password checking stays in `app.py` via Werkzeug's `check_password_hash()`; the
DB helper only fetches the row.

## Templates
- **Create:** none
- **Modify:**
  - `templates/login.html`
    - Refill the `email` input after a failed sign-in (`value="{{ email }}"`),
      never the password
  - `templates/base.html`
    - When `session.user_id` is set, the navbar shows the user's name and a
      "Sign out" link to `url_for('logout')` instead of "Sign in" and
      "Get started"
    - When no one is signed in, the navbar stays as it is today

## Files to change
- `app.py` — import `session` and `check_password_hash`; accept `GET` and
  `POST` on `/login`; replace the `/logout` stub; redirect signed-in users
  away from `/login` and `/register`
- `database/db.py` — add `get_user_by_email()`
- `templates/login.html` — see above
- `templates/base.html` — see above
- `static/css/style.css` — style for the signed-in user's name in the navbar
  (e.g. `.nav-user`), only if the existing `.nav-links` styles are not enough
- `CLAUDE.md` — mark `POST /login` and `GET /logout` as implemented in the
  route table

## Files to create
None.

## New dependencies
No new dependencies. `session` comes from Flask and `check_password_hash` from
Werkzeug, both already in `requirements.txt`.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only
- Passwords hashed with werkzeug — verify with `check_password_hash()`; never
  compare hashes or plain passwords by hand
- Use CSS variables — never hardcode hex values
- All templates extend `base.html`
- No DB logic in `app.py`; the login route only reads the form, calls
  `get_user_by_email()`, checks the password and responds
- Use `url_for()` for every internal link, form action and redirect
- Do not implement `/profile` — it stays a stub until Step 04. Redirecting to it
  after sign-in is expected to show the stub text for now
- Input handling:
  - Strip and lowercase `email` before looking it up, to match how Step 02
    stores it
  - Do not strip or alter the password
- Server-side validation, in this order:

  | Condition | Error message |
  |---|---|
  | Email or password empty | All fields are required. |
  | No user with that email, or wrong password | Invalid email or password. |

  - Use the same message for an unknown email and a wrong password, so the form
    does not reveal which emails are registered
- A failed sign-in re-renders `login.html` with `error` and `email` (status
  200); it does not use `abort()`
- On success:
  - Call `session.clear()` first, then set `session["user_id"]` and
    `session["user_name"]`
  - Redirect to `url_for('profile')`
- Logout:
  - Call `session.clear()`
  - `flash("You have been signed out.")` and redirect to `url_for('login')`
- Store only `user_id` and `user_name` in the session — never the password hash
  or the email
- Guest-only pages:
  - At the top of `login()` and `register()`, before handling `GET` or `POST`,
    redirect to `url_for('profile')` if `session.get("user_id")` is set
  - Put the check in one small helper so both routes share it; do not add a
    decorator or protect any other route in this step
  - No flash message on this redirect

## Out of scope
- A `login_required` decorator and protecting other routes (belongs with the
  steps that implement those routes)
- "Remember me", password reset, rate limiting and CSRF protection
- Changing `/logout` to `POST`

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors
- [ ] `GET /login` shows the form, with "Sign in" and "Get started" in the navbar
- [ ] Signing in as `demo@spendly.com` / `demo123` redirects to `/profile`
- [ ] After signing in, the navbar shows "Demo User" and "Sign out" on every
      page, and no longer shows "Sign in" or "Get started"
- [ ] Signing in as `DEMO@spendly.com` with a leading space also works
- [ ] A wrong password shows "Invalid email or password.", keeps the email
      filled in and leaves the password empty
- [ ] An unregistered email shows the same "Invalid email or password." message
- [ ] An empty email or password, posted without browser validation (for
      example with `curl`), shows "All fields are required."
- [ ] A newly registered account (Step 02 flow) can sign in straight away
- [ ] Clicking "Sign out" redirects to `/login`, shows "You have been signed
      out.", and the navbar shows "Sign in" and "Get started" again
- [ ] Visiting `/logout` when not signed in still redirects to `/login` without
      an error
- [ ] The session cookie does not contain the password hash or email (decode
      it, or check the code only sets `user_id` and `user_name`)
- [ ] While signed in, visiting `/login` or `/register` redirects to `/profile`
- [ ] While signed in, posting to `/login` or `/register` also redirects to
      `/profile`, and posting to `/register` creates no new user
- [ ] After signing out, `/login` and `/register` load normally again
- [ ] The landing, register, terms and privacy pages still load
