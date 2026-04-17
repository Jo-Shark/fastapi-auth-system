# FastAPI Auth System

> Secure authentication backend you can integrate in 1–2 days.

Build secure authentication for your app using FastAPI and PostgreSQL — without rebuilding it from scratch.

This project provides a ready-to-use backend for user registration, login, and JWT authentication — with built-in protection against common security risks.

This can be used as a standalone auth service or as part of a larger backend system.

✔ 86 automated tests passing and validated locally
✔ Auth flow verified (register, login, protected routes)

## What Problem This Solves

- Reduce security risks: authentication is easy to get wrong and can lead to serious vulnerabilities.
- Cut delivery time: avoid rebuilding auth boilerplate — get tested registration, login, protected routes, and migrations you can plug into your codebase.
- Improve operational readiness: readiness checks, audit logging, and consistent error patterns make incidents easier to detect and investigate.
- Scale with confidence: connection pooling and database-backed throttling support multi-worker and multi-instance deployments with predictable behavior.

## Who This Is For

- Product teams and founders who want secure, auditable authentication without dedicating a full sprint to infrastructure
- Engineering teams seeking a production-minded foundation they can extend and maintain
- Freelancers and integrators who need a reliable backend to embed into client projects
- Mobile backends, SaaS apps, microservices, and internal platforms requiring secure credential handling and clear operational behavior

## Example Use Cases

- Backend for a mobile app (login & user accounts)
- SaaS product authentication system
- Admin dashboard backend
- Internal business tools with user access control

## Why Use This

- Save development time by reusing a ready authentication system
- Avoid common security mistakes in login and password handling
- Start with a clean, tested backend structure
- Easily extend it for your own app or client project

## Need This Integrated Into Your Project?

I can help you:

- Integrate this backend into your app (web or mobile)
- Customize authentication (roles, permissions, logic)
- Deploy it to your server
- Extend it into a full backend system

To get started, send:
- Your project idea
- Your database setup (if available)
- Hosting details (if known)

I’ll help you set it up quickly.

I typically respond quickly and can help you get this running in a short time.

## Why This Repo

Most starter auth projects look fine in a demo and start falling apart the moment real deployment concerns show up.

This one is designed to hold up better:

* Argon2 password hashing for modern credential security
* JWT access tokens with explicit expiration and token type validation
* PostgreSQL-backed login throttling for safer multi-worker and multi-instance deployments
* Combined per-IP and per-email login throttling to reduce bypass opportunities
* Case-insensitive email handling from validation through database uniqueness
* Constant-time password verification fallback for missing users to reduce timing-based account enumeration
* Readiness checks and connection pooling for operational visibility
* Clean FastAPI structure that is easy to extend without turning into a monolith

If you need a solid auth core for a SaaS product, internal platform, mobile backend, or microservice, this gives you a strong starting point.

## What You Get

* `POST /auth/register` for user registration
* `POST /auth/login` for JWT-based authentication
* `GET /users/me` as a protected authenticated endpoint
* `GET /health` for liveness checks
* `GET /health/ready` for database-backed readiness checks
* Versioned SQL migrations for repeatable database setup
* Typed request and response models with Pydantic v2

## Production-Minded By Default

This repo is opinionated in the places that matter:

* Strong registration password rules
* Database-backed login attempt throttling with lockout windows
* Login audit logging for failed, throttled, and successful authentication events
* Consistent HTTP responses for auth and database failure scenarios
* Configurable PostgreSQL TLS support
* Startup database verification when you want strict boot guarantees
* Proxy-aware login throttling support for reverse-proxy deployments

It is a practical foundation, not just a tutorial project.

## Stack

* FastAPI
* PostgreSQL
* `psycopg` and `psycopg_pool`
* Pydantic v2
* Passlib with Argon2
* Pytest

## Quick Start

### 1. Create a virtual environment

Windows:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Linux / macOS:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

If you also want to run the tests locally:

```bash
pip install -r requirements-dev.txt
```

### 3. Create local environment files

Windows:

```powershell
Copy-Item app\database.env.example app\database.env
Copy-Item app\jwt_sec.env.example app\jwt_sec.env
```

Linux / macOS:

```bash
cp app/database.env.example app/database.env
cp app/jwt_sec.env.example app/jwt_sec.env
```

### 4. Configure your environment

The app loads two local files:

* `app/database.env` for database and runtime connectivity settings
* `app/jwt_sec.env` for JWT and authentication throttling settings

`app/database.env`

* `DB_NAME`
* `DB_USER`
* `DB_PASSWORD`
* `DB_HOST`
* `DB_PORT`
* `DB_CONNECT_TIMEOUT_SECONDS`
* `DB_POOL_MIN_SIZE`
* `DB_POOL_MAX_SIZE`
* `DB_POOL_TIMEOUT_SECONDS`
* `VERIFY_DB_ON_STARTUP`
* `DB_APPLICATION_NAME`
* `DB_SSLMODE`
* `DB_SSLROOTCERT`
* `DB_SSLCERT`
* `DB_SSLKEY`

`app/jwt_sec.env`

* `SECRET_KEY`
* `ALGORITHM`
* `ACCESS_TOKEN_EXPIRE_MINUTES`
* `MAX_FAILED_LOGIN_ATTEMPTS`
* `FAILED_LOGIN_WINDOW_SECONDS`
* `LOGIN_LOCKOUT_SECONDS`
* `LOGIN_THROTTLE_BACKEND`
* `TRUST_PROXY_HEADERS_FOR_LOGIN`

### 5. Apply migrations

Windows:

```powershell
.\.venv\Scripts\python.exe -m app.db.migrate
```

Linux / macOS:

```bash
python -m app.db.migrate
```

### 6. Run the API

Windows:

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

Linux / macOS:

```bash
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000
```

For local development, add `--reload`.

Swagger UI will be available at:

```text
http://127.0.0.1:8000/docs
```

## Example Requests

Register:

```bash
curl -X POST http://127.0.0.1:8000/auth/register \
-H "Content-Type: application/json" \
-d '{"email": "test@example.com", "password": "StrongPassword123!"}'
```

Login:

```bash
curl -X POST http://127.0.0.1:8000/auth/login \
-H "Content-Type: application/json" \
-d '{"email": "test@example.com", "password": "StrongPassword123!"}'
```

Use the returned token like this:

```text
Authorization: Bearer <access_token>
```

## Project Shape

* `app/main.py` wires the FastAPI app, lifespan, and health endpoints
* `app/routers/` contains the API route handlers
* `app/core/` holds config, security, dependencies, and login throttling
* `app/crud/` contains database access logic
* `app/db/migrations/` stores versioned SQL migrations
* `app/db/schema.sql` provides a schema snapshot
* `tests/` covers the main runtime and auth flows
* `requirements-dev.txt` installs the test-only dependencies

## Run Tests

Windows:

```powershell
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Linux / macOS:

```bash
python -m pytest -q
```

## Validation Status

Latest local verification for this repo:

* `86` automated tests passed
* The API started successfully with `python -m uvicorn app.main:app --reload`
* Endpoints were exercised live locally through Swagger UI at `http://127.0.0.1:8000/docs`
* Register, login, protected route access, and health endpoints were manually verified in the running app

### API Documentation

![Swagger UI](assets/swagger.png)
![Swagger UI Expanded](assets/full-swagger-looks-expanded.png)

### Tested Endpoints

![Swagger Tests](assets/swagger-tests-result.png)

### Test Suite (Pytest)

![Pytest Results - Part 1](assets/pytest-test-1.PNG)
![Pytest Results - Part 2](assets/pytest-test-2.PNG)

## What's Included

* FastAPI authentication backend source code
* JWT login flow with protected route example
* PostgreSQL persistence and connection pooling
* SQL migrations and schema snapshot
* Login throttling with database-backed and in-memory options
* Pydantic request and response models
* Automated test suite covering runtime and auth behavior
* Example environment files and setup documentation

## What's Not Included

* Frontend UI beyond Swagger / OpenAPI docs
* Email verification, password reset emails, or SMTP integration
* OAuth, social login, SSO, or refresh-token flows
* Admin dashboard or user management UI
* Containerization, reverse proxy config, or cloud deployment templates
* External monitoring, alerting, or managed secret storage
* Formal security audit, compliance certification, or penetration test report

## Deployment Notes

* Make sure PostgreSQL is running and reachable before enabling strict startup verification
* Keep `LOGIN_THROTTLE_BACKEND=database` for multi-worker or multi-instance deployments
* Only enable `TRUST_PROXY_HEADERS_FOR_LOGIN=true` behind a trusted reverse proxy
* Use a long random `SECRET_KEY` in production
* Prefer `DB_SSLMODE=require` or a certificate-verifying mode for remote PostgreSQL
* Apply migrations as part of deployment before starting the app
* Run Uvicorn behind a process manager or container orchestrator instead of using `--reload`
* Route application logs to centralized logging and monitor failed/throttled login events
* Keep `app/database.env` and `app/jwt_sec.env` out of version control and inject secrets securely in production

## Bottom Line

If you want a FastAPI auth foundation that is cleaner than a tutorial and lighter than a full platform, this repo gives you a credible place to start shipping.

## License

This project is licensed under the MIT License.