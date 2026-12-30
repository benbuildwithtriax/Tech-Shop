# Tech Shop

A modern, full-stack e-commerce platform for discovering, purchasing and managing technology products.

Tech Shop is a complete online store: a fast, server-rendered storefront, a real checkout with stock reservation and refunds, and an admin area for running the business. It ships with a realistic demo catalogue so it can be explored in a minute, and it deploys to Vercel or to any host that runs Python.

![Tech Shop homepage](docs/screenshots/home.png)

## Contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [Technology](#technology)
- [Architecture](#architecture)
- [Run it locally](#run-it-locally)
- [Configuration](#configuration)
- [Database, migrations and demo data](#database-migrations-and-demo-data)
- [Testing](#testing)
- [Production](#production)
- [Deploying to Vercel](#deploying-to-vercel)
- [The public demo](#the-public-demo)
- [Security](#security)
- [Known limitations](#known-limitations)

## What it does

### For shoppers

- **Discovery.** Homepage with featured products, new arrivals, bestsellers, deals, categories, brands and recently viewed items. Search with live suggestions. Listings filter by category, brand, price, rating, availability and offers, sort six ways, and paginate. Every filter is a plain URL, so results can be shared and bookmarked.
- **Product pages.** Picture gallery with zoom, options (storage, colour, size) with their own price and stock, specifications, discounts shown against the usual price, live stock, delivery estimates, reviews from customers who bought the product, related products and "frequently bought together".
- **Compare and save.** Compare up to four products side by side. Keep a wishlist.
- **Cart.** Works before signing in and merges into the account afterwards. Promo codes, a free-delivery progress meter, and totals that are always priced by the server.
- **Checkout.** Delivery details, standard or express delivery, order review, payment. Placing an order reserves its stock; an unpaid order releases it after 30 minutes.
- **Account.** Order history with delivery tracking and refund status, profile, password, email confirmation, password reset.
- **Light and dark themes**, responsive from 320 px up, keyboard accessible.

### For the shop owner

- **Dashboard.** Revenue, orders, average order value and new customers against the previous period, a revenue chart, orders that need attention, top products and low stock.
- **Analytics.** Any date range compared with the period before it: revenue and orders per day, revenue by category and by delivery state, top products, CSV export.
- **Products.** Create and edit products with pictures (upload or web address, reorderable), categories, brands, options, prices, discounts, specifications and featured status. Archive instead of delete, so order history stays intact.
- **Orders.** Filter by status and payment. Mark as shipped with carrier and tracking number, mark as delivered, cancel with automatic restock and refund, retry a failed refund.
- **Inventory.** Stock levels per product and option, low-stock alerts, manual adjustments with a reason, and a complete history of every stock change (sales, cancellations, adjustments) with who made it.
- **Customers.** Order count, spend and history per customer.
- **Promo codes.** Percentage or fixed discounts with minimum spend, usage limits and expiry.
- **Settings.** Delivery fees, free-delivery threshold, announcement bar, low-stock threshold, contact details, and a read-out of how the deployment is configured.

## Screenshots

| | |
|---|---|
| ![Category listing with filters](docs/screenshots/listing.png) Listing with filters | ![Product page](docs/screenshots/product.png) Product page |
| ![Cart with a promo code applied](docs/screenshots/cart.png) Cart | ![Product page in the dark theme](docs/screenshots/product-dark.png) Dark theme |
| ![Admin dashboard](docs/screenshots/admin-dashboard.png) Admin dashboard | ![Admin analytics](docs/screenshots/admin-analytics.png) Analytics |
| ![Admin inventory](docs/screenshots/admin-inventory.png) Inventory | ![Admin products](docs/screenshots/admin-products.png) Products |

![Home, listing and product page on a phone](docs/screenshots/mobile.png)

## Technology

| Layer | Choice |
|---|---|
| Server | Python 3.12+, Flask 3 |
| Data | SQLAlchemy 2, Alembic migrations, PostgreSQL (SQLite for quick local runs) |
| Auth | JWT in httpOnly cookies with CSRF double-submit (Flask-JWT-Extended), revocable sessions |
| Validation | Marshmallow |
| Pages | Jinja templates rendered on the server |
| Browser | Vanilla ES modules and hand-written CSS. No framework, no bundler, no build step |
| Payments | Paystack, or a clearly labelled simulated provider for demos |
| Images | Pillow (validation and re-encoding), local disk or Vercel Blob |
| Tests | pytest (API and pages), Playwright (browser journeys) |

There is deliberately no front-end build. Pages arrive as complete HTML, which is what makes them fast and indexable; JavaScript then adds the cart, search suggestions, account features and the admin screens.

## Architecture

```
wsgi.py               WSGI entry point (Vercel, gunicorn)
run.py                Local development server
app/
  __init__.py         App factory: extensions, blueprints, error handling, security headers
  config.py           Every setting, read from the environment, validated at start-up
  models/             SQLAlchemy models (users, items, variants, orders, stock movements, coupons...)
  routes/             JSON API under /api (auth, catalogue, cart, checkout, payments, admin...)
  services/           Business logic: pricing, inventory, orders, payments, analytics, storage, seed
  web/                Server-rendered pages, sitemap.xml, robots.txt
  templates/          Jinja templates: storefront, account, admin shell
public/static/        CSS, ES modules, fonts, icons, catalogue pictures (served by the CDN on Vercel)
migrations/           Alembic migration history
scripts/              Catalogue artwork generator and maintenance scripts
tests/                API and page tests
e2e/                  Browser tests
```

A few decisions worth knowing about:

- **One pricing function.** `app/services/pricing.py` prices the cart preview and the real order, so the total a customer sees is the total they are charged. Prices sent by the browser are ignored.
- **Stock is a ledger.** Every change to stock goes through `app/services/inventory.py`, which locks the row, refuses to go below zero and writes a movement record. Placing an order reserves stock; expiry, cancellation and refund return it.
- **Payments are confirmed by the server.** An order is marked paid only after the provider confirms it, by signed webhook or by server-side verification, for exactly the expected amount. The browser's return from the payment page is never trusted.
- **The admin pages hold no data.** `/admin` serves an empty shell; every figure and action goes through `/api/admin/*`, which checks the role on each request. Signed-in customers get a 404 for the shell itself.
- **Strict Content-Security-Policy.** Pages allow scripts and styles only from the site itself: no inline script, no inline style, no third-party code.

## Run it locally

Requires Python 3.12 or newer.

```bash
git clone https://github.com/benbuildwithtriax/Tech-Shop.git
cd Tech-Shop
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env               # Windows: copy .env.example .env
```

Open `.env` and set `SECRET_KEY` and `JWT_SECRET_KEY` to two different random values:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

For a first look, also set `DEMO_MODE=true` and `REQUIRE_EMAIL_VERIFICATION=false`. Then create the database, load the demo shop and start the server:

```bash
flask db upgrade
flask seed-demo
flask create-admin                 # asks for an email and password
python run.py
```

The shop is at <http://127.0.0.1:5000> and the admin area at <http://127.0.0.1:5000/admin>.

With no `DATABASE_URL` a SQLite file is created in the project folder. With no Paystack key, checkout uses the simulated payment page. With `MAIL_BACKEND=console`, emails (confirmation, password reset, receipts) are written to the terminal instead of being sent.

## Configuration

All configuration is by environment variable. [.env.example](.env.example) lists every one with an explanation. The essentials:

| Variable | Purpose |
|---|---|
| `SECRET_KEY`, `JWT_SECRET_KEY` | Signing keys. Required, random, different from each other |
| `APP_ENV` | `development`, `testing` or `production` (the default when unset) |
| `DATABASE_URL` | PostgreSQL connection string. Required in production |
| `SITE_URL` | Public address of the site, for emails, the sitemap and link previews |
| `DEMO_MODE` | `true` labels the site as a demonstration and enables the read-only admin viewer |
| `PAYMENT_PROVIDER` | `paystack` or `demo`. Defaults to `paystack` when a key is set |
| `PAYSTACK_SECRET_KEY` | Paystack secret key. A live key is required in production and refused elsewhere |
| `MAIL_BACKEND`, `MAIL_*` | `smtp` with server details to send email; `console` to log it |
| `STORAGE_BACKEND`, `BLOB_READ_WRITE_TOKEN` | Where uploaded pictures go: `local` disk or `vercel_blob` |
| `RATELIMIT_STORAGE_URI` | Where rate-limit counters live (`redis://...` or `memory://`) |
| `CRON_SECRET` | Protects the scheduled order-expiry endpoint |

In production the app checks its own configuration when it starts and refuses to run with an unsafe one, such as a placeholder secret, SQLite, debug mode, insecure cookies, a test payment key, or simulated payments without `DEMO_MODE`. The error names each problem.

## Database, migrations and demo data

```bash
flask db upgrade            # create or update the schema
flask db migrate -m "..."   # generate a migration after changing a model
flask db downgrade          # undo the latest migration

flask seed-demo             # load the demo shop into an empty database
flask seed-demo --reset     # wipe and reload it (admin accounts are kept)
flask create-admin          # create an administrator, or promote an existing account
flask expire-orders         # release stock held by unpaid, expired orders
```

`seed-demo` creates 34 products across 9 categories and 10 brands, with options, specifications and pictures, plus 24 customers, about 150 orders spread over the past months, reviews, promo codes (`WELCOME10`, `SAVE5000`) and stock history. Everything in it is invented: the brands are fictional and customer emails use `example.com`. It refuses to touch a database that already has products unless `--reset` is given, and `--reset` is refused in production unless `DEMO_MODE=true`.

The product pictures are generated by `python -m scripts.build_catalog_art` and committed, so nothing needs to be downloaded or licensed.

## Testing

```bash
pytest                      # API and page tests (about 2.5 minutes)
pytest e2e                  # browser tests; first run: python -m playwright install chromium
pip-audit -r requirements.txt
```

- **`tests/`** has 355 tests covering authentication and session revocation, CSRF, rate limits, catalogue search and filters, options, pricing and promo codes, checkout and stock reservation, payments, webhooks and refunds, order fulfilment, inventory, the admin API, demo-mode restrictions, uploads, configuration checks, page rendering, metadata, the sitemap and security headers.
- **`e2e/`** drives a real browser through the customer journey (browse, search, options, cart, promo code, sign-up, checkout, declined and successful payment, order tracking, compare, wishlist) and the owner's journey (new product with options, stock adjustment, shipping, cancellation and refund, promo code, settings), then checks that the read-only demo viewer can change nothing. Each test runs at desktop and phone sizes and fails on any script error, unexpected failed request or sideways scrolling.

To run the API tests against PostgreSQL, point `TEST_DATABASE_URL` at a disposable database whose name contains `test`:

```bash
TEST_DATABASE_URL=postgresql+psycopg://user:password@localhost/techshop_test pytest
```

## Production

Any host that runs a WSGI application works. The app object is `wsgi:app`.

```bash
pip install -r requirements.txt gunicorn
flask db upgrade
gunicorn wsgi:app --workers 3 --bind 0.0.0.0:8000
```

Checklist:

1. PostgreSQL, with `DATABASE_URL` set.
2. `APP_ENV=production`, real secrets, `JWT_COOKIE_SECURE=true`, HTTPS, and `SITE_URL` set to the public address.
3. SMTP details, so customers receive confirmation, reset and receipt emails.
4. A live Paystack key, with Paystack's webhook pointed at `https://YOUR-DOMAIN/api/payments/webhook`.
5. `TRUSTED_PROXY_COUNT` set to the number of proxies in front of the app, so rate limiting sees real client addresses.
6. `flask create-admin` for the first administrator.
7. Somewhere durable for uploaded pictures: a persistent disk, or Vercel Blob.
8. A scheduler (cron) running `flask expire-orders` every few minutes. The built-in timer only runs under `python run.py`; visits to the shop also release expired holds, so this is a backstop for quiet periods.

There is no asset build. Static files are served from `public/static`.

## Deploying to Vercel

The repository includes [vercel.json](vercel.json) and [wsgi.py](wsgi.py), which Vercel detects as a Flask application and runs as a single function (Python 3.13, pinned in `.python-version`). Static files under `public/` are served by Vercel's CDN; every other request goes to the app.

1. **Database.** Create a PostgreSQL database (Neon, Supabase or Vercel Postgres all work) and copy its *pooled* connection string. Use the `postgresql+psycopg://` scheme.
2. **Import the repository** in Vercel. No framework preset, build command or output directory is needed.
3. **Environment variables.** Add these under Project Settings → Environment Variables:

   | Variable | Value |
   |---|---|
   | `APP_ENV` | `production` |
   | `SECRET_KEY`, `JWT_SECRET_KEY` | two different random values |
   | `DATABASE_URL` | the pooled connection string |
   | `JWT_COOKIE_SECURE` | `true` |
   | `RATELIMIT_STORAGE_URI` | `memory://`, or a Redis URL |
   | `CRON_SECRET` | a random value |
   | `SITE_URL` | your domain, if it isn't the default Vercel one |

   For a **public demo**, add `DEMO_MODE=true`, `PAYMENT_PROVIDER=demo` and `REQUIRE_EMAIL_VERIFICATION=false`. For a **real shop**, add `PAYSTACK_SECRET_KEY` (live), `MAIL_BACKEND=smtp` and the `MAIL_*` settings instead.

4. **Create the schema and data** from your own machine, pointing at the production database:

   ```bash
   export DATABASE_URL="postgresql+psycopg://..."   # the same value as on Vercel
   export SECRET_KEY=any-local-value JWT_SECRET_KEY=another-local-value APP_ENV=development
   flask db upgrade
   flask seed-demo          # demo deployments only
   flask create-admin
   ```

   Run `flask db upgrade` again whenever a release adds a migration.

5. **Deploy.** Check `https://YOUR-DOMAIN/api/health`, then the shop. If a required setting is missing or unsafe, every page shows "Tech Shop isn't configured yet" with the names of the settings to fix, and the function log has the detail.

Things that differ on Vercel:

- **Uploads.** A serverless function has no persistent disk. Connect a Vercel Blob store to the project (this adds `BLOB_READ_WRITE_TOKEN`) to enable picture uploads. Without one, uploads are switched off and the admin adds pictures by web address.
- **Expired orders.** There is no long-running process for the background timer, so unpaid orders are released when the shop is visited, and by the daily cron job declared in `vercel.json`.
- **Rate limits.** With `memory://`, counters are kept per function instance, which is weaker than on a single server. Use Redis (for example Upstash) to share them.

## The public demo

With `DEMO_MODE=true`:

- Every page carries a banner saying the store is a demonstration, and the help page explains what that means.
- With `PAYMENT_PROVIDER=demo`, checkout ends on a page labelled as a simulated payment, where the visitor chooses whether it succeeds or fails. No card details are requested and nothing is charged. Orders paid this way are marked "Simulated payment" for the customer and in the admin area.
- The sign-in page offers **View the admin area (read-only)**. This signs the visitor in as a restricted viewer that can open every admin screen but cannot save anything: every write is refused by the server, not just hidden in the interface. Customer names, emails, phone numbers and addresses are masked for this viewer, and search by customer is disabled so masked details cannot be guessed.
- No administrator password is published anywhere. Real administrators are created with `flask create-admin` and are unaffected by demo mode.

Visitors can register their own account to try the cart, checkout, order tracking, wishlist and reviews. To return the demo to its starting state, run `flask seed-demo --reset`.

## Security

- Passwords are hashed with PBKDF2-SHA256. Sessions are httpOnly, SameSite cookies with CSRF tokens on every state-changing request, and can be revoked (sign-out, password change).
- Rate limits on sign-in, registration, password reset and other sensitive routes.
- Role checks on every admin API route; customers and visitors cannot see the admin shell or its data.
- Security headers on every response: Content-Security-Policy without inline script or style, `frame-ancestors 'none'`, `nosniff`, Referrer-Policy, Permissions-Policy, and HSTS in production.
- Uploaded pictures are size-limited, verified as real images, and re-encoded before being stored.
- Payment webhooks are verified by signature; amounts are checked against the order before it is marked paid.
- No secrets are stored in the repository. `.env` is git-ignored.

To report a vulnerability, please open a private security advisory on the repository rather than a public issue.

## Known limitations

- **One currency and market.** Prices are in Nigerian naira and delivery covers Nigerian states. Paystack is the only real payment provider.
- **Customers cannot cancel their own orders.** Cancellation and refunds are done by staff from the admin area.
- **One promo code per order,** and no per-customer usage limit.
- **The newsletter only collects sign-ups.** Sending is left to an email tool; subscribers can be exported as CSV.
- **Search is simple text matching,** not full-text search with ranking or typo tolerance. It suits catalogues in the thousands; a larger shop would want a search index.
- **Recommendations are simple.** "Frequently bought together" counts which products share paid orders, and stays hidden for a product until such orders exist. Related products come from the same category and brand.
- **Catalogue pictures are illustrations** generated for the demo, not product photography.
- **Pillow 13.0.0 has an open advisory (CVE-2026-137940) with no fixed release at the time of writing.** Image uploads are restricted to administrators, size-limited and re-encoded. Upgrade Pillow when a fix is published.
- **Verification status.** The test suites pass on SQLite and PostgreSQL, and the WSGI entry point and production configuration checks are exercised locally. The project has not been deployed to Vercel, or run against Vercel Blob, live Paystack or a real SMTP server, as part of its test process. Treat the first deployment as a staging run.
