[README.md](https://github.com/user-attachments/files/36095611/README.md)
# AKMORI

**Intelligent Work & Approval Management System**

AKMORI is a backend application for organizing work inside an organization and managing structured approval processes. Its V1 foundation brings together organization membership, projects, tasks, sequential approvals, workflow versioning, leave requests, notifications, and approval decision history.

> **Product principle:** People First. Progress Together.  
> AKMORI is intended to help people coordinate work and make accountable decisions. AI, where introduced in a future iteration, should assist people rather than replace human accountability.

## Current project status

- **Milestone:** V1 backend development checkpoint
- **API version:** `0.1.0`
- **Repository branch at checkpoint:** `main`
- **Checkpoint commit:** `c09d628`
- **Regression test result recorded on 9 December 2026:** `198 passed, 1 warning`
- **Status:** Development milestone; not certified or represented as production-ready

The warning recorded at the checkpoint concerns the deprecated use of `httpx` with Starlette's test client. It did not cause the test suite to fail.

## What is implemented

- User registration and authentication endpoints
- Password hashing and JWT bearer authentication
- Organization creation and membership management
- Organization roles and ownership transfer
- Organization-scoped projects and tasks
- Task assignment, update, and archive operations
- Sequential approval workflows
- Workflow versioning and per-version task configuration
- Approval request submission and decisions
- Decision Passport response containing approval decision history
- Leave requests processed through approval workflows
- In-app notifications and read/unread operations
- PostgreSQL persistence, SQLAlchemy ORM, and Alembic migrations

See [Product Overview](docs/PRODUCT_OVERVIEW.md), [Architecture](docs/ARCHITECTURE.md), and [API Reference](docs/API_REFERENCE.md).

## Technology stack

| Area | Technology |
|---|---|
| API | FastAPI |
| Language | Python |
| Database | PostgreSQL |
| ORM | SQLAlchemy |
| Migrations | Alembic |
| Database driver | Psycopg 3 |
| Validation / schemas | Pydantic through FastAPI |
| Authentication | JWT bearer tokens |
| Password hashing | `pwdlib` recommended password hash configuration |
| Testing | pytest and HTTPX |

Exact pinned dependencies are maintained in `requirements.txt`.

## Repository layout

The application code is organized around these areas:

```text
app/
  api/          HTTP routes and authentication dependencies
  db/           SQLAlchemy base, session, and database dependencies
  models/       SQLAlchemy database models
  schemas/      Request and response schemas
  services/     Business logic
migrations/     Alembic migration environment and revisions
tests/          Automated tests
.env.example    Safe environment-variable template
requirements.txt
alembic.ini
```

This is a conceptual map of the repository's observed structure; consult the repository for the complete current file tree.

## Quick start

Prerequisites:
- Python version compatible with the pinned dependencies in `requirements.txt`
- PostgreSQL available locally or remotely
- Git

1. Clone the repository and enter its directory:

   ```bash
   git clone https://github.com/ACELION12/AKMORI.git
   cd AKMORI
   ```

2. Create and activate a virtual environment:

   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```

3. Install dependencies:

   ```bash
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   ```

4. Create your local environment file:

   ```bash
   cp .env.example .env
   ```

5. Edit `.env` with the credentials and database details for your own PostgreSQL instance. Generate a unique, strong `JWT_SECRET_KEY`. Never commit `.env`.

6. Create the PostgreSQL database matching `DB_NAME` in `.env`.

7. Apply database migrations:

   ```bash
   alembic upgrade head
   ```

8. Start the development API:

   ```bash
   uvicorn app.main:app --reload
   ```

9. Open the interactive API documentation:

   - Swagger UI: `http://127.0.0.1:8000/docs`
   - ReDoc: `http://127.0.0.1:8000/redoc`

The environment template currently uses `localhost:1817` as its database port. Change it if your PostgreSQL instance listens on another port.

## Run tests

From the repository root, with the virtual environment activated:

```bash
pytest
```

The recorded V1 checkpoint result was **198 passed**. Re-run the suite in your own environment before making changes or creating a new release. See [Testing and Release](docs/TESTING_AND_RELEASE.md).

## Important scope boundaries

The current checkpoint is a backend milestone. Do not assume that it includes:
- A completed frontend or production user interface
- A production deployment configuration
- General-purpose organization-wide audit logging
- AI endpoints or an implemented AI assistant
- Enterprise SSO, MFA, rate limiting, or compliance certification
- Production monitoring, backup automation, or disaster recovery

The Decision Passport is an approval-history feature; it should not be described as a complete general-purpose audit-log subsystem.

## Documentation index

- [Product Overview](docs/PRODUCT_OVERVIEW.md)
- [Architecture](docs/ARCHITECTURE.md)
- [API Reference](docs/API_REFERENCE.md)
- [Data Model](docs/DATA_MODEL.md)
- [Security Notes](docs/SECURITY.md)
- [Development Setup](docs/DEVELOPMENT_SETUP.md)
- [Testing and Release](docs/TESTING_AND_RELEASE.md)
- [Roadmap and Known Limitations](docs/ROADMAP_AND_KNOWN_LIMITATIONS.md)
- [V1 Changelog](docs/CHANGELOG.md)
- [Demo Guide](docs/DEMO_GUIDE.md)

## License

No license grant is documented here. Check the repository for a `LICENSE` file before reusing or redistributing this software.
