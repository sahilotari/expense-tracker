# Spec: Profile Page Design

## Overview
Replace the `/profile` raw-string stub with a designed profile page, which is
where users land after signing in. This step covers the layout and visuals
only. The page has four parts: a user info card, a row of summary stats, a
recent-transactions table and a spending-by-category breakdown. All of it is
filled with hard-coded placeholder data from the route, not from the database.
The page is for signed-in users only, so guests are sent to `/login`. Building
the design before the data lets the layout settle first. A later step will swap
the placeholder data for real queries against the `users` and `expenses`
tables, without changing the template's structure.

## Depends on
- Step 01 — Database setup (`users` and `expenses` tables, seeded demo user)
- Step 02 — Registration
- Step 03 — Login and Logout (`session["user_id"]`, `session["user_name"]`, the
  post-login redirect to `/profile`, and the signed-in navbar)

## Routes
- `GET /profile` — render `profile.html` with placeholder data — logged-in
  (guests are redirected to `/login`)

No other new routes.

## Database changes
No database changes. This step does not read from or write to the database.
`users` already has `name`, `email` and `created_at`, and `expenses` already has
`amount`, `category`, `date` and `description`, so the later real-data step will
need no schema changes either.

## Templates
- **Create:**
  - `templates/profile.html` — extends `base.html`, loads `profile.css` through
    `{% block head %}`, sets `{% block title %}` to "Profile — Spendly", and
    has these sections:
    1. **User info card** — an avatar circle with the user's initials, their
       name, email and "Member since" date
    2. **Summary stats** — three stat cards: total spent, number of
       transactions and top category
    3. **Recent transactions** — a table with date, description, category (as a
       badge) and amount columns, amounts right-aligned
    4. **Spending by category** — one row per category with its name, amount
       and a horizontal bar sized by its share of the total, drawn with CSS
       width (no chart library)
- **Modify:** none (`base.html` already shows the signed-in navbar)

## Files to change
- `app.py`
  - Replace the `/profile` stub with a route that redirects guests to
    `url_for('login')` and otherwise renders `profile.html`
  - Add a small helper, e.g. `placeholder_profile()`, that returns the
    placeholder data as a dict, so the route just calls it and renders
- `CLAUDE.md` — update the `GET /profile` row in the route table to
  "Implemented (design, placeholder data)", and add `profile.css` to the
  architecture tree

## Files to create
- `templates/profile.html`
- `static/css/profile.css`

## New dependencies
No new dependencies.

## Rules for implementation
- No SQLAlchemy or ORMs
- Parameterised queries only (no queries are expected in this step)
- Passwords hashed with werkzeug (no password handling in this step)
- Use CSS variables — never hardcode hex values
  - Reuse the variables in `style.css` (`--paper-card`, `--border`, `--accent`,
    `--accent-light`, `--ink-muted`, `--radius-md`, `--font-display`, …)
  - If a new variable is truly needed, add it to `:root` in `style.css`
- All templates extend `base.html`
- Page-specific styles go in `static/css/profile.css`, never inline `<style>`
  tags or `style=""` attributes
  - One exception: each category bar's width may be set inline as
    `style="width: {{ pct }}%"`, because it is data, not styling
- Use `url_for()` for every internal link and redirect
- No DB calls in this step. Do not add functions to `database/db.py`
- Placeholder data:
  - The name comes from `session["user_name"]` so the page greets the real
    user. Everything else (email, member-since date, stats, transactions,
    categories) is placeholder data
  - All amounts are in INR, shown as `₹` with thousands separators and two
    decimals, e.g. `₹1,450.00`. Format them in Jinja (e.g.
    `"₹{:,.2f}".format(amount)`), not as pre-formatted strings
  - Use the seed categories: Food, Transport, Bills, Health, Shopping,
    Entertainment, Other
  - Use five to eight recent transactions, newest first
  - Category percentages must add up to 100, and the totals must match the
    stats cards
- Guest check:
  - At the top of `profile()`, if `session.get("user_id")` is not set,
    redirect to `url_for('login')` with no flash message
  - Keep it inline or in a small helper; do not add a `login_required`
    decorator in this step
- Layout:
  - Responsive: stat cards in one row on desktop and stacked below roughly
    `640px`; the table scrolls horizontally on narrow screens rather than
    overflowing the page
  - Match the existing visual language (cards on `--paper-card`, `--border`
    borders, `--radius-md` corners, `--font-display` for headings)
- Vanilla HTML/CSS only. No JS is needed; if any is added it goes in
  `static/js/main.js` or the template's `{% block scripts %}`, with no
  libraries
- Do not implement `/expenses/add`, `/expenses/<id>/edit` or
  `/expenses/<id>/delete`. Buttons that link to them are optional, but if added
  they must use `url_for()`

## Out of scope
- Real data from the database (totals, transactions, member-since date)
- Editing the profile, changing the password or uploading an avatar
- Date filtering, pagination and charts drawn with a library
- A reusable `login_required` decorator

## Definition of done
- [ ] `python app.py` starts on port 5001 without errors
- [ ] Visiting `/profile` while signed out redirects to `/login`
- [ ] Signing in as `demo@spendly.com` / `demo123` lands on `/profile` and
      shows the designed page, not the old "coming in Step 4" text
- [ ] The user info card shows "Demo User", initials "DU", an email and a
      "Member since" date
- [ ] Signing in as a newly registered user shows that user's name and
      initials in the card
- [ ] Three stat cards show total spent, transaction count and top category,
      and the numbers match the table and the category breakdown
- [ ] The recent-transactions table shows date, description, category badge and
      amount, newest first, with amounts right-aligned
- [ ] Every amount on the page is shown as `₹` with two decimals and thousands
      separators (e.g. `₹2,199.00`)
- [ ] The category breakdown shows a bar for each category, with widths that
      reflect each share and percentages that add up to 100
- [ ] The page title in the browser tab is "Profile — Spendly"
- [ ] The navbar shows the user's name and "Sign out", and signing out from the
      profile page works
- [ ] At a width of about 375px, the stat cards stack, nothing overflows
      horizontally, and the table scrolls inside its own container
- [ ] `profile.css` contains no hex colour values (`grep -E '#[0-9a-fA-F]{3,6}'
      static/css/profile.css` returns nothing)
- [ ] `profile.html` has no `<style>` tags, and no inline `style=""` except the
      category bar widths
- [ ] The landing, register, login, terms and privacy pages still load and look
      unchanged
