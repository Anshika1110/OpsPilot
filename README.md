# OpsPilot

OpsPilot is a support operations prototype built with FastAPI, PostgreSQL, Streamlit, Pandas, and an optional Gemini integration. It analyzes incoming requests, routes them to a department, and gives an agent a response draft to review. Approvals are simulated; nothing is sent externally.

## The problem

Support teams spend time reading unstructured requests, deciding urgency, routing cases, and drafting responses. OpsPilot helps turn each request into a prioritized, searchable ticket with a recommended next action while keeping a human responsible for the response.

## What works

- Accepts a customer name, email, subject, and support request entered by staff.
- Classifies category, sentiment and priority; assigns a department by category; and generates a recommended action and response draft. Ticket management presents the highest-priority work first.
- Uses Gemini when configured and its output validates; otherwise identifies its deterministic rules as `Rule-Based`.
- Lets an agent search and filter tickets, edit or regenerate a draft, approve or reject it, and resolve the ticket. An edited or regenerated draft requires approval again.
- Persists tickets and activity history in PostgreSQL, with SQLite available for local development.
- Supports administrator-created accounts, password sign-in, and viewer, agent, and administrator roles.
- Shows ticket totals, resolution rate, category, sentiment, department and priority charts, and resolution trends.
- Shows the five most recent matching tickets on the overview and provides a paginated, searchable ticket queue.
- Includes REST API documentation, automated tests, and a Docker Compose configuration.

## Architecture

```text
Support request → Streamlit dashboard → FastAPI REST API → PostgreSQL
                                         │
                                         ├→ Gemini API, validated output
                                         └→ Rule-Based fallback
Agent review → edit / approve / reject → activity history → analytics
```

## Screenshots

Analytics using the project's fictional example tickets:

![Analytics overview](docs/screenshots/analytics.jpg)

![Ticket categories](docs/screenshots/categories.jpg)

## Try a workflow

Create a ticket with customer `Aarav Mehta`, email `aarav@example.com`, subject `Payment issue`, and description `My payment was deducted but the order is not confirmed.` With no Gemini key, the rules route it to Finance with High priority. Open Ticket management, edit and approve the response, then resolve it. The Overview and Analytics pages reflect the stored state. All names and addresses in this example are fictional.

The dashboard is an internal workspace for authorized staff. An agent or administrator enters the customer's details; the app classifies the request and suggests a draft for human review. A viewer can read tickets but cannot create or change them. There is no customer-facing form, automatic inbox import, or customer messaging.

## Quick start with Docker

1. Install and start Docker Desktop.
2. In this folder, copy `.env.example` to `.env` and set a strong `POSTGRES_PASSWORD`. Optionally add `GEMINI_API_KEY` to the same file; do not share or commit it.
3. Run `docker compose up -d --build` from the `opspilot` directory.
4. Create the first administrator once by running `docker compose exec api python -m backend.bootstrap_admin` in a terminal. Enter a username and a temporary password when prompted; the password is not displayed. Bootstrap is available only when no accounts exist.
5. Open the dashboard at http://localhost:8501, sign in as that administrator, and change the temporary password. API documentation is at http://localhost:18080/docs.

If either Docker port is in use, set `API_HOST_PORT` or `DASHBOARD_HOST_PORT` in `.env` to an available port and restart Compose. These settings affect the host ports only; communication between containers is unchanged.

PostgreSQL data is stored in a Docker volume. Compose does not use the `DATABASE_URL` value in `.env`: it constructs the container connection using the `POSTGRES_*` variables. Changes to database credentials after the volume is initialized require a managed database-user password update; changing `.env` alone will not update existing PostgreSQL credentials.

Administrators can create approved users from the dashboard's Administration page and disable other accounts. Share temporary passwords privately; each new user must change theirs on first login. Viewers can read tickets and analytics, agents can also manage ticket workflows, and administrators can additionally manage accounts. There is no public signup. Sessions expire after eight hours, are revoked on logout or password change, and are lost if the dashboard session is refreshed. Five failed sign-in attempts lock that account for 15 minutes.

## Local development without Docker

Create a Python 3.12 or 3.13 virtual environment and install `requirements.txt`. Copy `.env.example` to `.env` and add a fresh Gemini key there if available. To use an existing local PostgreSQL instance, set `DATABASE_URL`; otherwise the API uses the local SQLite development fallback. In separate terminals from this folder, run:

```bash
python run_api.py
streamlit run frontend/app.py
```

Before signing in for the first time, run `python -m backend.bootstrap_admin` from this folder and follow the prompts. `run_api.py` and the bootstrap command load `.env` without overriding existing shell variables. Direct `uvicorn` commands do not automatically load the file. Run `python -m pytest -q` for the tests. The standard suite uses an isolated in-memory SQLite database, mocks external Gemini calls, and checks a Streamlit-to-API ticket submission. The optional PostgreSQL tests are skipped unless `TEST_POSTGRES_URL` points to a disposable database.

The PostgreSQL integration test creates a ticket and changes its state. Point `TEST_POSTGRES_URL` only at a dedicated disposable test database; do not use a production database. `compose.validation.yaml` can expose a separate Compose project's PostgreSQL service on local port 55432 for this purpose.

An older local environment file may be preserved as `.env.local`. It is ignored by Git and excluded from Docker builds, but it is not automatically loaded. To enable Gemini, create a fresh API key and configure it in your shell or Docker `.env`; never paste it into chat. If any key was previously shared, revoke it before using a replacement.

## Flow and architecture

Streamlit communicates with the FastAPI REST API. New complaints are classified with Gemini when configured, then validated using Pydantic. If Gemini is unavailable or invalid, a deterministic Rule-Based engine provides the result. Category determines the responsible department; the management queue sorts by priority (Critical, High, Medium, Low), then newest within each priority. This is queue ordering, not a notification or automatic reassignment to a different team. FastAPI stores tickets and activity history in SQLAlchemy-backed PostgreSQL; Pandas supports dashboard tables and charts.

Agents can edit a draft, approve or reject it, and resolve an approved ticket. Changing an approved draft returns the ticket to review. No external email, payment, refund, CRM integration or customer messaging is performed.

## API overview

| Endpoint | Purpose |
| --- | --- |
| `POST /tickets` | Validate, analyze, route, and store a new request |
| `GET /tickets` | List and filter tickets |
| `GET /tickets/page` | Paginate and filter tickets, including counts and an optional ticket anchor |
| `GET /tickets/{id}` | Retrieve ticket details and activity |
| `PUT /tickets/{id}/draft` | Save a draft and return it to review |
| `POST /tickets/{id}/regenerate` | Generate a new draft |
| `POST /tickets/{id}/approve` | Approve a reviewed draft without sending it |
| `POST /tickets/{id}/reject` | Return a response to review |
| `POST /tickets/{id}/resolve` | Resolve a ticket after approval |
| `GET /analytics/summary` | Retrieve dashboard metrics and distributions |

Interactive API documentation is available at `/docs` while the backend runs.

## Current limitations

This is a development prototype, not an internet-facing production service. Deployment still requires public hosting, HTTPS, shared login rate limiting, MFA, secure password recovery, CSRF and session review, actor-attributed audit logging, schema migrations, background processing, and durable monitoring. Only run it on a trusted local machine; do not enter real customer personal data. `create_all` creates new tables but will not migrate existing schemas. The database is empty on first run: create tickets to populate it.

When Gemini is enabled, the request subject, description, and customer name are sent to Google for analysis. Do not use real customer information until the organization has reviewed its privacy obligations and provider settings.

## Resume description

**OpsPilot — AI-Powered Support Workflow Platform**  
Python, FastAPI, Streamlit, PostgreSQL, Pandas, Gemini, Docker

- Built a ticket workflow that classifies support requests, identifies sentiment and priority, recommends actions, and routes cases to departments.
- Implemented REST APIs and PostgreSQL persistence for tickets and activity history, with human review and approval of generated response drafts.
- Added validated Gemini integration with a transparent rule-based fallback and a dashboard showing ticket and resolution trends.

Claims about live Gemini usage, deployment, external communications, user numbers, or performance should only be added after they are verified.
