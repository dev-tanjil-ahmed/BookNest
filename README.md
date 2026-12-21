# BookNest - Online Book Store

BookNest is an online bookstore built with Django. Customers can browse and
search books, register with an email OTP, manage a cart, place orders and pay by
Cash on Delivery or ShurjoPay. Staff manage orders and sales from a dashboard.

## Features

**Catalog**
* Home page with the 8 most recently added in-stock books
* Search by title, author name or ISBN, and filter by category
* Book detail pages with percentage discounts and stock tracking

**Accounts**
* Registration verified by a 6-digit email OTP
* Login with email and password
* Password change, and OTP-based password reset
* OTP expires after 5 minutes, can be resent after 60 seconds, and allows
  5 attempts
* Profile with name, email, phone and avatar (up to 5 MB)

**Cart and orders**
* Add, update and remove items; quantities are limited to available stock
* Checkout with an option to save the delivery address
* Stock is re-checked and reduced when the order is placed
* Order history and order details
* Customers can cancel an order while it is *Processing*; stock is restored

**Payments**
* Cash on Delivery
* ShurjoPay online payment, verified on the server (order ID, amount and
  currency are checked before an order is marked paid)
* Failed or cancelled payments can be retried

**Staff and admin**
* Dashboard: totals, book list and deletion, users, orders, order status updates
  and sales report
* Django admin with the Jazzmin theme

## Tech stack

| Part | Used |
|---|---|
| Backend | Python 3.12+, Django 6 |
| Database | SQLite |
| Frontend | Django templates |
| Admin theme | django-jazzmin |
| Images | Pillow |
| Payment | ShurjoPay (via `requests`) |
| Email | Gmail SMTP |
| Configuration | python-dotenv |

## Project structure

```
booknest/     Project settings and root URLs
accounts/     Custom user, profile, registration, OTP, password reset
catalog/      Categories, authors, books, gallery images, search
cart/         Shopping cart and header item count
orders/       Checkout, delivery addresses, orders, cancellation
payments/     Cash on Delivery and ShurjoPay
dashboard/    Staff dashboard (own templates and CSS)
templates/    Site templates
static/       Site static files
media/        Uploaded files (not committed)
```

## Setup

You need Python 3.12 or newer. Create a fresh virtual environment; do not reuse
a `venv` folder copied from another computer.

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env              # Windows: copy .env.example .env
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Fill in `.env` before testing email or online payment. Then open
http://127.0.0.1:8000/ and add categories, authors and books from
http://127.0.0.1:8000/admin/.

## Environment variables

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Django secret key; use a long random string |
| `DEBUG` | `True` for development, `False` in production |
| `ALLOWED_HOSTS` | Comma-separated host names |
| `EMAIL_HOST_USER` | Gmail address that sends OTP emails |
| `EMAIL_HOST_PASSWORD` | Google *app password* for that account |
| `DEFAULT_FROM_EMAIL` | Sender address (defaults to `EMAIL_HOST_USER`) |
| `SHURJOPAY_BASE_URL` | ShurjoPay API URL (sandbox or live) |
| `SHURJOPAY_USERNAME` | Merchant username |
| `SHURJOPAY_PASSWORD` | Merchant password |
| `SHURJOPAY_PREFIX` | Order prefix (default `NOK`) |
| `SHURJOPAY_CUSTOMER_POST_CODE` | Fallback postal code (default `1000`) |
| `SHURJOPAY_RETURN_URL` | `<your-site>/payments/callback/` |
| `SHURJOPAY_CANCEL_URL` | `<your-site>/payments/cancel/` |

Never commit `.env`.

## Main URLs

| URL | Page |
|---|---|
| `/` | Home |
| `/books/` | Book list and search |
| `/books/<slug>/` | Book details |
| `/accounts/register/` | Register |
| `/accounts/login/` | Log in |
| `/accounts/password-reset/` | Reset password |
| `/accounts/profile/` | Profile |
| `/cart/` | Cart |
| `/orders/checkout/` | Checkout |
| `/orders/my-orders/` | My orders |
| `/dashboard/` | Staff dashboard (staff accounts only) |
| `/admin/` | Django admin |

## Delivery fee

| Condition | Fee (BDT) |
|---|---|
| Subtotal 1500 or more | Free |
| City name contains "Dhaka" | 60 |
| Other cities | 120 |

## Order status

`Processing` → `Confirmed` → `Shipped` → `Delivered`, or `Cancelled`.

A successful ShurjoPay payment confirms a processing order. Staff can set any
status except *Cancelled*. The sales figures count confirmed, shipped and
delivered orders.

## Tests

```bash
python manage.py test
```

## Deployment notes

The default settings are for local development. Before going live:

* Set `DEBUG=False`, a strong `SECRET_KEY` and your domain in `ALLOWED_HOSTS`.
* Run `python manage.py collectstatic`, and serve static and media files with a
  web server (Django does not serve them when `DEBUG=False`).
* Use HTTPS, secure cookie settings and the live ShurjoPay URL and credentials.
* Run `python manage.py check --deploy`.

## License

MIT. See [LICENSE](LICENSE).
