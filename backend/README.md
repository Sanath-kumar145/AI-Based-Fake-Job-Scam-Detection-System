# Fake Job Scam Detection — Backend

Modular Python/Flask REST API backend for the AI-Based Fake Job Scam Detection System.

Implemented milestones:
- **Milestone 1:** Flask application factory, environment config, CORS, health check, JSON error handling, Pytest suite.
- **Milestone 2:** MongoDB Atlas (PyMongo) integration with startup/live `ping`, sanitized error handling, and `GET /api/health/db`.
- **Milestone 3:** JWT authentication, user registration/login/logout with MongoDB token blocklist, role-based authorization (`user` / `admin`), profile management, password change, and single-use hashed password reset flow.

## Project Structure

```text
backend/
├── app/
│   ├── __init__.py                 # Flask app factory, CORS, JWT, MongoDB, error handlers
│   ├── config.py                   # Environment-based configuration
│   ├── extensions.py               # CORS, JWTManager, PyMongo client & index setup
│   ├── middleware/
│   │   ├── __init__.py
│   │   └── auth_middleware.py      # JWT callbacks, auth_required, role_required
│   ├── models/
│   │   ├── __init__.py
│   │   ├── user_model.py           # User schema helpers & safe serialization
│   │   └── token_model.py          # Blocklist & hashed reset token helpers
│   ├── routes/
│   │   ├── __init__.py             # Blueprint registration
│   │   ├── health_routes.py        # /api/health, /api/health/db
│   │   ├── auth_routes.py          # /api/auth/*
│   │   └── user_routes.py          # /api/users/*
│   ├── services/
│   │   ├── __init__.py
│   │   ├── auth_service.py         # Auth, profile, and password-reset logic
│   │   └── email_service.py        # Email service abstraction (SMTP implementation)
│   └── utils/
│       ├── __init__.py
│       ├── responses.py            # Standardized JSON response helpers
│       └── validators.py           # Input normalization & validation helpers
├── tests/
│   ├── test_health.py              # App startup, health, CORS & error tests
│   ├── test_database.py            # MongoDB init, ping & failure redaction tests
│   └── test_auth.py                # Auth, JWT, blocklist, RBAC, profile & reset tests
├── .env.example                    # Placeholder environment variables
├── .gitignore
├── requirements.txt
├── run.py
└── README.md
```

## Setup

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
```

Generate strong secrets for `.env`:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

## Environment Variables

| Variable | Description | Default |
| --- | --- | --- |
| `FLASK_ENV` | Active environment (`development`, `testing`, `production`) | `development` |
| `FLASK_HOST` | Host interface to bind the dev server | `127.0.0.1` |
| `FLASK_PORT` | Port to run the dev server | `5000` |
| `SECRET_KEY` | Strong random Flask secret key | `None` |
| `JWT_SECRET_KEY` | Strong random JWT signing secret (falls back to `SECRET_KEY`) | `SECRET_KEY` |
| `JWT_ACCESS_TOKEN_EXPIRES_MINUTES` | JWT access token lifetime in minutes | `60` |
| `CORS_ORIGINS` | Comma-separated allowed React origins | `http://localhost:3000,http://localhost:5173` |
| `MONGO_URI` | MongoDB Atlas connection string (`mongodb+srv://...`) | `None` |
| `MONGO_DB_NAME` | Target MongoDB database name | `fake_job_detection` |
| `MONGO_CONNECT_TIMEOUT_MS` | PyMongo connect timeout (ms) | `5000` |
| `MONGO_SERVER_SELECTION_TIMEOUT_MS` | PyMongo server selection timeout (ms) | `5000` |
| `MONGO_SOCKET_TIMEOUT_MS` | PyMongo socket timeout (ms) | `10000` |
| `PASSWORD_RESET_TOKEN_EXPIRES_MINUTES` | Single-use reset token lifetime (minutes) | `30` |
| `FRONTEND_RESET_PASSWORD_URL` | React reset-password page URL used in reset links | `http://localhost:3000/reset-password` |
| `MAIL_SERVER` | SMTP host for password reset emails (optional) | `None` |
| `MAIL_PORT` | SMTP port | `587` |
| `MAIL_USE_TLS` | Enable STARTTLS (`true`/`false`) | `true` |
| `MAIL_USERNAME` | SMTP username | `None` |
| `MAIL_PASSWORD` | SMTP password | `None` |
| `MAIL_FROM` | Sender address (`From` header) | `MAIL_USERNAME` |

> **Security note:** Never put real credentials in `.env.example` or commit `.env`. Use a least-privilege Atlas user scoped to `fake_job_detection` only.

## Running the Server

```powershell
python run.py
```

Server starts at `http://127.0.0.1:5000`.

## API Endpoints

### Health Endpoints

- `GET /api/health` — Service status (`200 OK`).
- `GET /api/health/db` — Live MongoDB Atlas `ping` check (`200 OK` or `503 Service Unavailable`).

### Authentication Endpoints (`/api/auth`)

| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/auth/register` | Public | Register a new `user` account (ignores any supplied `role`) |
| `POST` | `/api/auth/login` | Public | Authenticate credentials and issue a Bearer JWT |
| `POST` | `/api/auth/logout` | Bearer JWT | Revoke the current JWT in MongoDB `token_blocklist` |
| `GET` | `/api/auth/me` | Bearer JWT | Get the authenticated user's sanitized info |
| `POST` | `/api/auth/forgot-password` | Public | Generate a single-use hashed reset token (generic response) |
| `POST` | `/api/auth/reset-password` | Public | Consume a valid reset token atomically and update password |

#### Example: Register

```json
POST /api/auth/register
{
  "full_name": "Sample User",
  "email": "user@example.com",
  "phone": "9876543210",
  "password": "ExamplePassword123"
}
```

#### Example: Login Response (`200 OK`)

```json
{
  "success": true,
  "message": "Login successful",
  "data": {
    "access_token": "JWT_TOKEN",
    "user": {
      "id": "USER_ID",
      "full_name": "Sample User",
      "email": "user@example.com",
      "phone": "9876543210",
      "role": "user",
      "is_active": true,
      "created_at": "2026-12-28T10:00:00+00:00",
      "updated_at": "2026-12-28T10:00:00+00:00"
    }
  }
}
```

#### Using JWT Authentication

Send the token on protected requests via the `Authorization` header:

```http
Authorization: Bearer <JWT_TOKEN>
```

### User Profile & RBAC Endpoints (`/api/users`)

| Method | Endpoint | Auth / Role | Description |
| --- | --- | --- | --- |
| `GET` | `/api/users/profile` | Bearer JWT | Retrieve own profile |
| `PUT` | `/api/users/profile` | Bearer JWT | Update `full_name` and/or `phone` only |
| `PUT` | `/api/users/change-password` | Bearer JWT | Change password after verifying `current_password` |
| `GET` | `/api/users/admin-check` | Bearer JWT (`admin`) | Admin-only RBAC verification endpoint |

Profile updates explicitly reject attempts to modify `role`, `password_hash`, `is_active`, or `email`.

### Password Reset Email Setup

`SMTPEmailService` sends reset links when `MAIL_SERVER`, `MAIL_USERNAME`, `MAIL_PASSWORD`, and `MAIL_FROM` are configured. When SMTP variables are not set:
- Reset tokens are still securely generated, SHA-256 hashed, stored in `password_reset_tokens` with TTL expiration, and **never** returned in API responses.
- The backend logs a warning stating SMTP is not configured instead of pretending emails were sent.
- To enable real delivery, configure an SMTP provider in `backend/.env`.

## MongoDB Collections & Indexes

Automatically ensured on startup (idempotent) when MongoDB is connected:

- `users`
  - `uniq_users_email` — unique index on normalized `email`
- `token_blocklist`
  - `uniq_blocklist_jti` — unique index on JWT `jti`
  - `ttl_blocklist_expires_at` — TTL index on `expires_at` (`expireAfterSeconds=0`)
- `password_reset_tokens`
  - `uniq_reset_token_hash` — unique index on SHA-256 `token_hash`
  - `idx_reset_user_id` — lookup index on `user_id`
  - `ttl_reset_expires_at` — TTL index on `expires_at` (`expireAfterSeconds=0`)

## Running Tests

With the virtual environment active inside `backend/`:

```powershell
python -m pytest -v
```

All automated tests run in complete isolation from MongoDB Atlas and SMTP using `TestingConfig`, mocked clients, in-memory collections, and a fake email service.
