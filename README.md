# Finance Tracker API (Django)

A Django REST API for tracking income, expenses, categories, and summary analytics with role-based access control.

## Features
- Token-based authentication
- Role-based access (`admin`, `analyst`, `viewer`)
- Categories, transactions, and analytics endpoints
- Audit logging for sensitive actions
- Seed command for demo data

## Quick Start

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py seed_data
python manage.py runserver
```

API base URL: `http://127.0.0.1:8000/api/`

## Demo Credentials
- `admin_user` / `admin123`
- `analyst_user` / `analyst123`
- `viewer_user` / `viewer123`

## API Endpoints
- `POST /api/auth/login/`
- `POST /api/auth/logout/`
- `GET  /api/auth/me/`
- `GET  /api/categories/`
- `POST /api/categories/`
- `DELETE /api/categories/{id}/`
- `GET  /api/transactions/`
- `POST /api/transactions/`
- `GET  /api/transactions/{id}/`
- `PUT  /api/transactions/{id}/`
- `DELETE /api/transactions/{id}/`
- `GET  /api/summary/`
- `GET  /api/summary/categories/`
- `GET  /api/summary/monthly/`
- `GET  /api/summary/recent/`
- `GET  /api/users/` (admin only)
- `POST /api/users/` (admin only)
- `GET  /api/users/{id}/` (admin only)
- `PUT  /api/users/{id}/` (admin only)
- `DELETE /api/users/{id}/` (admin only)
- `GET  /api/audit/` (admin only)

## Tests

```bash
python manage.py test
```

## Notes
- Uses a custom user model: `project.User`.
- Default database is SQLite (`db.sqlite3`).

