# PenExchange

PenExchange is my ITC4214 Internet Programming project: a Django marketplace for fountain pens. It includes searchable listings, user accounts, simulated purchases and separate customer, employee and administrator roles.

[Live Application](https://vtsevis.pythonanywhere.com/)

## Features

- Marketplace with category, brand, nib, condition, seller and price filters, sorting and pagination.
- Listing photographs, limited-edition details and seller locations.
- Account profiles, favourites, recently viewed pens and personalised recommendations.
- Seller tools for creating and editing listings.
- Two-step checkout with shipping details, separate billing addresses and optional inspection at €50 per selected pen.
- Shipping calculated once per seller: €5 within the same city, €10 elsewhere in the same country and €20 internationally.
- Private order history with timestamps displayed in the viewer's local time zone.
- Custom administration for listings, categories, users, permissions and reviews.
- Administrator analytics with date and category filters.
- Responsive Bootstrap interface with light and dark themes.

Checkout and the €50-per-pen inspection workflow are simulations. No real payment is processed or card details stored.

## Technology

Python 3.12, Django 5.2, SQLite, Bootstrap 5.3, Chart.js 4.5 and vanilla JavaScript. Python dependencies are pinned in `requirements.txt`; browser libraries are included in `market/static/vendor/`.

## Installation

Requires Python 3.10 or later. The following commands use Windows Command Prompt:

```cmd
git clone https://github.com/vtsevis/PenExchange---Internet-Programming-Final-Project.git PenExchange
cd PenExchange
python -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
set "DJANGO_DEBUG=True"
python manage.py migrate
python manage.py seed_demo
python manage.py runserver
```

The development server runs at [http://127.0.0.1:8000/](http://127.0.0.1:8000/).

## Demo Data

`seed_demo` creates 20 listings, three main categories, six subcategories, six accounts and sample activity. Listing data and photographs are stored in `market/data/`. Rerunning the command preserves existing records and passwords.

| Role | Accounts | Access |
| --- | --- | --- |
| Customers | `member`, `seller`, `seller2`, `seller3` | Buying, selling and managing their own listings |
| Elevated Users | `employee` | Global listing management and review moderation |
| Full Admin | `admin` | Unrestricted administration and analytics |

New demo accounts use the `DEMO_PASSWORD` environment variable, defaulting to `PenDemo!4214`. These credentials apply to locally seeded accounts.

## Configuration

Settings are read from environment variables. `.env.example` documents the variables; the application does not load that file automatically.

| Variable | Purpose |
| --- | --- |
| `DJANGO_DEBUG` | Enables development mode when set to `True`; defaults to `False` |
| `DJANGO_SECRET_KEY` | Required when debug mode is disabled |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated allowed hostnames; defaults to local hosts |
| `DJANGO_CSRF_TRUSTED_ORIGINS` | Comma-separated trusted origins, where required |
| `DEMO_PASSWORD` | Password assigned when creating demo accounts |

The deployed application uses PythonAnywhere with HTTPS, `DEBUG=False`, a private secret key and configured static/media directories. The WSGI entry point is `config/wsgi.py`.

## Tests

```cmd
python manage.py test
python manage.py check
```

The test suite covers permissions, ownership, validation, checkout, stock, shipping, inspections at €50 per pen, reviews, recommendations, analytics and repeatable demo setup.

## Project Structure

| Path | Contents |
| --- | --- |
| `config/` | Django settings, URL routing and WSGI configuration |
| `market/models.py` | Database models |
| `market/forms.py` | Forms and validation |
| `market/views.py` | Application views and JSON endpoints |
| `market/templates/` | Django HTML templates |
| `market/static/` | Stylesheets, JavaScript, images and browser libraries |
| `market/data/` | Demo listings, photographs and source references |
| `market/management/commands/seed_demo.py` | Demo-data setup command |
| `market/migrations/` | Database schema and data migrations |
| `market/tests.py` | Automated tests |

## Credits

Photograph credits and pricing references are recorded in [PHOTO-SOURCES.txt](market/data/PHOTO-SOURCES.txt) and [PRICE-SOURCES.txt](market/data/PRICE-SOURCES.txt).

Browser-library versions and licence information are documented in [market/static/vendor/](market/static/vendor/README.txt).

United Nations Statistics Division. (n.d.). *Standard country or area codes for statistical use (M49).* Retrieved December 13, 2026, from [https://unstats.un.org/unsd/methodology/M49/](https://unstats.un.org/unsd/methodology/M49/)
