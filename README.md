# Furaha USSD backend

A Python/FastAPI backend for Furaha's low-bandwidth worker and employer journeys. It uses PostgreSQL, SQLAlchemy, and Alembic. USSD is handled at `POST /api/telecom/ussd`; Africa's Talking callback fields are `sessionId`, `serviceCode`, `phoneNumber`, and `text`.

## Requirements

- Python 3.11 or newer
- PostgreSQL 14 or newer
- An Africa's Talking developer account and USSD sandbox application for testing

## Local setup

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env
```

Set `DATABASE_URL` in `.env` to a PostgreSQL connection string, then create the database and apply its schema:

```powershell
createdb furaha
alembic upgrade head
uvicorn furaha.main:app --reload --app-dir src
```

The service listens on `http://127.0.0.1:8000`. Health check: `GET /health`. The USSD response is plain text beginning with `CON ` or `END `.

## Environment variables

| Variable | Required | Default | Description |
| --- | --- | --- | --- |
| `DATABASE_URL` | Yes outside tests | `postgresql+psycopg://furaha:furaha@localhost:5432/furaha` | SQLAlchemy PostgreSQL connection URL. |
| `USSD_SESSION_TTL_MINUTES` | No | `20` | Idle lifetime for persistent USSD sessions. |
| `USSD_MAX_RESPONSE_LENGTH` | No | `182` | Maximum response length, including `CON`/`END`. |

Never commit `.env` or production database credentials.

## Africa's Talking sandbox

1. Create an application in the Africa's Talking developer portal and enable its USSD sandbox channel.
2. Configure its callback URL as `https://<public-host>/api/telecom/ussd`. For local development, expose the service through a temporary HTTPS tunnel.
3. Use the sandbox service code and sandbox subscriber numbers supplied by the portal. The callback must be form-urlencoded with `sessionId`, `serviceCode`, `phoneNumber`, and cumulative `text`.
4. Confirm that the response body is plain text and begins with `CON ` to continue or `END ` to finish. Exercise registration, application, and offer flows in the sandbox before requesting production access.
5. In production, use HTTPS and the provider's supported callback network restrictions at the ingress. Do not treat caller-supplied callback fields as trusted authentication.

Example callback:

```powershell
Invoke-WebRequest -Method Post `
  -Uri http://127.0.0.1:8000/api/telecom/ussd `
  -ContentType "application/x-www-form-urlencoded" `
  -Body "sessionId=ATSandboxSession1&serviceCode=%2A384%2A123%23&phoneNumber=%2B254712345678&text="
```

## Verification and job publishing

Employer registrations are saved with `verification_status=pending`. Posting, offering workers, and worker-facing job discovery require `verified`. Verification is an operator workflow and is deliberately not exposed through USSD. After conducting the applicable checks, an authorized operator can update the profile through the normal admin process; for a local sandbox only:

```sql
UPDATE employer_profiles
SET verification_status = 'verified'
WHERE user_id = (SELECT id FROM users WHERE phone_number = '254712345678');
```

Job details are collected and shown for confirmation before an active job record is created. Unconfirmed details remain only in the expiring USSD session.

## Tests

```powershell
python -m pip install -e ".[dev]"
pytest
```

Tests use an isolated SQLite database and do not send requests to Africa's Talking. Sandbox testing is still required before production deployment.

## Scope and operational notes

- Session state, collected answers, expiry, and duplicate callback responses are persisted in PostgreSQL.
- Application uniqueness is enforced by a database constraint. Booking creation and application acceptance occur in the same request transaction.
- Workers see only active, future jobs from verified employers with open capacity. Employer and worker operations are scoped to their profiles.
- This project does not implement SMS, payment processing, or a separate matching engine.
