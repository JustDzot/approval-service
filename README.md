# approval-service

Backend service for approving, rejecting or cancelling content before publication.
Publications, scenarios, users and workspaces belong to other services; this
service only stores references to them (ids) and the approval lifecycle.

Stack: **Python 3.12 + FastAPI + SQLAlchemy + Alembic**. SQLite for a zero-setup
local run, PostgreSQL via docker-compose.

## Contents

- [Quick start (Docker)](#quick-start-docker)
- [Quick start (local Python)](#quick-start-local-python)
- [Running tests](#running-tests)
- [API](#api)
- [Auth model](#auth-model)
- [Design notes / how the constraints are met](#design-notes--how-the-constraints-are-met)

## Quick start (Docker)

```bash
docker compose up --build
```

This starts Postgres, waits for it to be healthy, runs Alembic migrations, and
starts the API on `http://localhost:8000`.

```bash
curl http://localhost:8000/health
curl http://localhost:8000/ready
```

## Quick start (local Python)

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# SQLite by default, no extra setup needed
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

The service listens on `http://127.0.0.1:8000`. Interactive docs (Swagger UI)
are at `http://127.0.0.1:8000/docs`.

To use Postgres locally instead of SQLite, set `DATABASE_URL` before running
the two commands above, e.g.:

```bash
export DATABASE_URL=postgresql+psycopg2://approval:approval@localhost:5432/approval_service
```

See `.env.example` for all configuration.

## Running tests

```bash
pip install -r requirements.txt
python -m pytest
```

Tests use an in-memory SQLite database (see `tests/conftest.py`) and don't
touch whatever `DATABASE_URL` is set to, so they're safe to run alongside a
running dev server. 31 tests cover: health/readiness, auth (missing headers,
workspace mismatch, missing permission), request creation and validation,
idempotency (create and decisions), listing/filtering/pagination, the
approve/reject/cancel state machine including the "no transition out of a
final state" rule, workspace isolation, and that audit/outbox rows are
actually written.

## API

All resource endpoints are namespaced under a workspace:

```
GET  /health
GET  /ready

POST /api/v1/workspaces/{workspace_id}/approval-requests
GET  /api/v1/workspaces/{workspace_id}/approval-requests
GET  /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}
POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/approve
POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/reject
POST /api/v1/workspaces/{workspace_id}/approval-requests/{request_id}/cancel
```

### Create a request

```bash
curl -X POST http://localhost:8000/api/v1/workspaces/ws_1/approval-requests \
  -H "Content-Type: application/json" \
  -H "X-User-Id: usr_1" \
  -H "X-Workspace-Id: ws_1" \
  -H "X-Actions: approval:create" \
  -H "Idempotency-Key: 3f1e2b6a-..." \
  -d '{
    "sourceType": "publication",
    "sourceId": "pub_123",
    "title": "Instagram reel draft",
    "description": "Needs final approval",
    "reviewerUserIds": ["usr_1", "usr_2"]
  }'
```

`sourceType` is one of `publication`, `scenario`, `edit`, `external`.
`sourceId` and `reviewerUserIds` are opaque external ids — this service does
not validate that they exist elsewhere, only that they're well-formed
strings.

The `Idempotency-Key` header is optional but recommended for any client that
might retry (see [Idempotency](#idempotency-and-retries) below).

### List requests in a workspace

```
GET /api/v1/workspaces/ws_1/approval-requests?status=pending&sourceType=publication&limit=20&offset=0
```

`status` and `sourceType` are optional filters. Response:

```json
{
  "items": [ { "...": "..." } ],
  "total": 1,
  "limit": 20,
  "offset": 0
}
```

### Get one request

```
GET /api/v1/workspaces/ws_1/approval-requests/{request_id}
```

Returns 404 if the request doesn't exist **or** belongs to a different
workspace than the one in the URL/headers — the two cases are
indistinguishable from the outside, on purpose.

### Decide

```bash
# approve
curl -X POST .../approval-requests/{id}/approve -d '{"comment": "Approved"}'

# reject
curl -X POST .../approval-requests/{id}/reject -d '{"reason": "Brand tone is wrong"}'

# cancel
curl -X POST .../approval-requests/{id}/cancel -d '{"reason": "Draft was removed"}'
```

Each of these requires the matching action (see below), records who made the
decision and when, and fails with `409 Conflict` if the request is already in
a final state (`approved`, `rejected` or `cancelled`) — a decision can only be
made once, and cannot be reversed through this API.

## Auth model

There's no real identity provider in this service, per the task. The stub
expects three pieces of information passed as headers, in place of whatever a
gateway/JWT would normally supply:

| Header           | Meaning                                                        |
|-------------------|------------------------------------------------------------------|
| `X-User-Id`       | acting user's external id                                        |
| `X-Workspace-Id`  | workspace the caller claims to be acting in                      |
| `X-Actions`       | comma-separated list of permitted actions for this call           |

Actions:

| Action             | Required for                        |
|---------------------|---------------------------------------|
| `approval:read`     | `GET` list / `GET` single             |
| `approval:create`   | `POST .../approval-requests`          |
| `approval:decide`   | `POST .../approve`, `POST .../reject` |
| `approval:cancel`   | `POST .../cancel`                     |

Behavior:

- Missing `X-User-Id` or `X-Workspace-Id` → `401`.
- `X-Workspace-Id` header not equal to the `{workspace_id}` in the URL path →
  `403`. This is the mechanism that keeps one workspace from ever touching
  another's data through this API: every query is additionally filtered by
  `workspace_id` at the database layer, so even a bug in this check couldn't
  leak cross-workspace data — it's defense in depth, not the only guard.
- `X-Actions` missing the action required by the endpoint → `403`.

In a real deployment, `app/auth.py` is the only file that would change: swap
the header-reading `get_principal` dependency for one that verifies a JWT (or
calls an internal auth service) and derives the same `Principal` object.
Nothing else in the service depends on how the principal was obtained.

## Design notes / how the constraints are met

**Workspace isolation.** Every read and write is scoped by `workspace_id` at
the query level (`filter_by(workspace_id=...)`), not just checked in the
auth layer. `GET` on a request from the wrong workspace returns `404`, not
`403`, so a caller can't even confirm a given `request_id` exists in a
workspace they don't have access to.

**No duplicate requests on client retry (idempotency).** `POST`s that create
or mutate state accept an `Idempotency-Key` header. The (`workspace_id`,
endpoint, key) tuple is stored together with a hash of the request body and
the response that was returned. A retried request with the same key and body
gets back the exact same response without re-running the operation. A
retried request with the same key but a **different** body is rejected with
`409` rather than silently doing the wrong thing. This applies uniformly to
create, approve, reject and cancel. (If the client sends no key, duplicate
calls are treated as separate requests — that's a client choice, documented
above.)

**No leaving a final state.** `approve`/`reject`/`cancel` all go through one
code path (`_apply_decision` in `app/services/approval_service.py`) which
checks `status in FINAL_STATUSES` before making any change and raises before
touching the row if so. This is enforced at the service layer, not just in
the HTTP handler, so it can't be bypassed by a future internal caller.

**Audit trail.** Every successful create/approve/reject/cancel writes an
`AuditLogEntry` row (`app/models.py`) in the same DB transaction as the state
change: who (`actor_user_id`), what changed (`from_status` → `to_status`,
`action`), and any comment/reason the client supplied, timestamped. This is
never exposed as a public endpoint in this task's scope, but the table
exists and is exercised by tests — a `GET .../audit-log` endpoint would be a
thin read on top of it.

**Ready for eventing.** State changes also write to an `outbox_events` table
in the same transaction (the transactional outbox pattern) — no HTTP call to
a broker is made inline. A separate worker can later poll
`WHERE published_at IS NULL`, publish `approval_request.created` /
`.approved` / `.rejected` / `.cancelled` events to whatever bus is chosen,
and mark rows published, all without touching this service's write path or
its transactional guarantees.

**No secrets/PII in responses, logs or events.** External ids
(`sourceId`, `reviewerUserIds`, actor/user ids) are opaque strings this
service never resolves to emails, tokens or URLs — it has no code path that
could even reach a provider payload or a signed URL, because it never talks
to the services that would issue them. Structured logs
(`app/logging_config.py`) only ever include ids, statuses and action names
that this service itself defines; free-text fields the client supplies
(title, description, comment, reason) are excluded from log lines by
construction — only their presence is logged, not their content. The same
free text is stored in the DB and returned to the caller in API responses
(since the caller supplied it), and copied into the audit entry and outbox
event payload for traceability, but never enriched with anything from an
external system.

**Migrations.** Schema is managed with Alembic (`alembic/versions/0001_initial.py`).
`docker compose up` runs `alembic upgrade head` automatically before starting
the API (see `Dockerfile`'s `CMD`); locally, run `python -m alembic upgrade
head` once after `pip install`.

## Project layout

```
app/
  main.py                    FastAPI app + router wiring
  config.py                  Settings (env vars)
  database.py                SQLAlchemy engine/session
  models.py                  ApprovalRequest, AuditLogEntry, OutboxEvent, IdempotencyRecord
  schemas.py                 Pydantic request/response models
  auth.py                    Header-based auth stub -> Principal
  logging_config.py          JSON structured logging
  routers/
    health.py                 /health, /ready
    approvals.py               approval-requests endpoints
  services/
    approval_service.py        business logic + state machine
    idempotency.py              idempotency-key store/lookup
alembic/                     migrations
tests/                       pytest suite
```
