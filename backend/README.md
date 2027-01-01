# ORAF-YOLO backend Â· B3

FastAPI serves accounts, authorization, service metadata and health probes. PostgreSQL stores users, access grants, refresh sessions and authentication events. The React application supports connected accounts and a separate local demo.

## Run locally

Use Python 3.13 with pip and venv. Docker is optional for application startup and unit tests. Start in the repository root and run the following in PowerShell.

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m app.main
```

On macOS or Linux, create the environment with `python3.13 -m venv .venv` and use `.venv/bin/python` for the remaining commands. The `test` extra installs HTTPX, pytest and pytest-cov. Runtime and test dependency versions live in [pyproject.toml](pyproject.toml).

Open [Swagger UI](http://127.0.0.1:8000/docs) or check [readiness](http://127.0.0.1:8000/health/ready). Use Ctrl+C to shut down. For local auto-reload, use `.\.venv\Scripts\python.exe -m uvicorn app.main:create_app --factory --reload --no-access-log`. When launching the Uvicorn CLI directly, supply its own `--host`, `--port` and `--log-level` options to change server defaults.

## Local PostgreSQL

Use Docker Desktop with Linux containers and Docker Compose v2, or an independently managed PostgreSQL server. The Compose service uses PostgreSQL 17 Bookworm, a project-scoped named volume and a port published only on `127.0.0.1`. Production does not require Compose.

From `backend/`, run this block in PowerShell. It creates a local, Git-ignored password file only on first use. Reuse the same file with the persistent volume. This example uses a generated hexadecimal password so it needs no URL encoding.

```powershell
if (-not (Test-Path -LiteralPath .env.postgres)) {
    "POSTGRES_PASSWORD=$([guid]::NewGuid().ToString('N'))" | Set-Content .env.postgres -Encoding ascii
}
$localDb = ConvertFrom-StringData (Get-Content -Raw .env.postgres)
$env:POSTGRES_PASSWORD = $localDb.POSTGRES_PASSWORD
$env:POSTGRES_USER = 'oraf'
$env:POSTGRES_DB = 'oraf_dev'
$env:POSTGRES_PORT = '5432'
$env:ORAF_DATABASE_URL = "postgresql+asyncpg://oraf:$($env:POSTGRES_PASSWORD)@127.0.0.1:5432/oraf_dev"

docker compose up -d --wait postgres
docker compose ps
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m app.main
```

The connection variables last for this PowerShell session. Repeat the block in a new terminal. To configure the API separately, copy `.env.example` to `.env` and set `ORAF_DATABASE_URL` there. Keep the Compose password in its separate file. If you change `POSTGRES_USER`, `POSTGRES_DB` or `POSTGRES_PORT`, update the URL too. Percent-encode special characters in user names and passwords.

Use Ctrl+C to stop Uvicorn. Manage PostgreSQL independently from the same configured shell.

```powershell
docker compose logs --tail 40 postgres
docker compose exec postgres pg_isready -h 127.0.0.1 -U oraf -d oraf_dev
docker compose stop postgres
docker compose start postgres
docker compose down
```

`down` retains the data volume. Avoid removing volumes containing data you want to keep. The local bootstrap role owns the development cluster. For deployment, supply credentials through your environment and restrict runtime and migration permissions separately.

## Configuration

Development runs without an env file. For local overrides, copy [.env.example](.env.example) to `backend/.env` if you do not already have one. Restart after changes. Process environment variables take priority over the file. Keep browser-facing `VITE_*` variables in the frontend configuration and keep credentials out of both examples.

| Variable | Development default | Meaning |
| --- | --- | --- |
| `ORAF_APP_NAME` | `ORAF-YOLO` | Public service name |
| `ORAF_APP_VERSION` | Package version | Public service version, independent of the URL version |
| `ORAF_ENVIRONMENT` | `development` | `development`, `testing` or `production` |
| `ORAF_DEBUG` | `false` | Emit response status at `DEBUG` level without enabling browser tracebacks |
| `ORAF_API_PREFIX` | `/api` | Absolute base path without a trailing slash. The router adds `/v1` |
| `ORAF_CORS_ORIGINS` | `["http://localhost:5173","http://127.0.0.1:5173"]` | JSON list of exact HTTP(S) origins, including any non-default port |
| `ORAF_LOG_LEVEL` | `INFO` | `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL` |
| `ORAF_HOST` | `127.0.0.1` | Bind IP address or `localhost` |
| `ORAF_PORT` | `8000` | TCP port from 1 to 65535 |
| `ORAF_DATABASE_URL` | Unset | Async PostgreSQL URL, optionally with a single `ssl` mode such as `?ssl=verify-full` |
| `ORAF_DB_POOL_SIZE` | 5 | Persistent pool capacity per worker, minimum 1 |
| `ORAF_DB_MAX_OVERFLOW` | 10 | Extra connections per worker, minimum 0 |
| `ORAF_DB_POOL_TIMEOUT` | 10 | Positive pool checkout timeout in seconds |
| `ORAF_DB_POOL_RECYCLE` | 1800 | Maximum connection age on checkout in seconds |
| `ORAF_DB_CHECK_TIMEOUT` | 3 | Time budget in seconds for a readiness check |
| `ORAF_DB_ECHO` | `false` | Development only. SQL parameters stay hidden. Avoid putting sensitive values into SQL literals |

Database settings also accept names without `ORAF_`, such as `DATABASE_URL` and `DB_POOL_SIZE`. Prefer the prefixed names and avoid setting both forms.

For production, set `ORAF_ENVIRONMENT=production`, `ORAF_JWT_SIGNING_KEY` and `ORAF_CORS_ORIGINS`. Supply the same randomly generated signing key to every replica via a secret store. Configure exact HTTPS frontend origins for credentialed GET, POST and PATCH requests. Use `[]` for a service with no browser clients.

The existing frontend client appends paths to `VITE_API_BASE_URL`. With its example base `http://localhost:8000/api`, the metadata path is `/v1/`. Health probes use the server root. The frontend has no Vite API proxy and requires no backend to run its demo.

## Endpoints

| GET path | HTTP status | Response |
| --- | --- | --- |
| `/health/live` | 200 | `{"status":"alive"}` when the HTTP process responds |
| `/health/ready` | 200 or 503 | `ready` after startup and a successful PostgreSQL probe, otherwise `not_ready` |
| `/api/v1/` | 200 | Public `name` and `version` |
| `/docs`, `/openapi.json` | 200 in development, 404 otherwise | Swagger UI and the OpenAPI schema |

Readiness runs `SELECT 1` through the application's SQLAlchemy pool. The application can start during an outage and recover on the next successful probe. A healthy response looks like this.

```json
{
  "status": "ready",
  "application": "ready",
  "dependencies": {
    "postgresql": "healthy",
    "yolo": "not_configured"
  }
}
```

Outside the application lifespan, `application` is `not_ready` and PostgreSQL is `not_checked`. After startup a missing URL returns `not_configured`, and a failed or timed-out check returns `unavailable`. All three cases return HTTP 503. Liveness never accesses PostgreSQL. YOLO remains unconfigured and is outside the readiness criteria.

## Accounts and authorization

After starting PostgreSQL and applying `alembic upgrade head`, start the frontend in connected mode from the repository root in another terminal.

```powershell
$env:VITE_DEMO_MODE = 'false'
$env:VITE_API_BASE_URL = 'http://127.0.0.1:8000/api'
npm run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

Open `http://127.0.0.1:5173/register`. Use the same hostname for the browser and API so the Strict cookie works. Production requires HTTPS and a same-site frontend and API. Use a common origin behind a reverse proxy or same-site subdomains.

| Method and path under `/api/v1` | Inputs and behavior |
| --- | --- |
| POST `/auth/register` | `full_name`, `email`, `password` (15â€“128 characters). Returns an unverified Viewer account. |
| POST `/auth/login` | `email`, `password`. Returns a short-lived bearer access token and sets a host-only HttpOnly refresh cookie. |
| POST `/auth/refresh` | Requires the cookie. Rotates it and returns a new access token. |
| POST `/auth/logout` | Revokes the cookie's session family and clears the cookie. Repeat calls return 204. |
| GET `/auth/me` | Bearer required. Returns profile, roles and effective permissions. |
| PATCH `/users/me` | Bearer required. Accepts only `full_name`. |
| POST `/auth/change-password` | Bearer, `current_password` and `new_password`. Ends all account sessions. |
| GET `/auth/roles` | Requires `super_admin` and `users.read`. Returns role grants from PostgreSQL. |

Send `X-ORAF-CSRF: 1` on each account POST or PATCH, including login. This custom header requires a CORS preflight for cross-origin browser requests. The API checks any supplied Origin against its allowlist on the actual request as well. The browser uses `credentials: include` and sends the bearer in the Authorization header. Its access token lives in memory. The production refresh cookie uses the `__Host-` prefix, Secure, HttpOnly, SameSite=Strict and path `/`.

**Session policy.** Defaults are HS256, a 10-minute access token and a 7-day absolute refresh-family lifetime. JWT validation requires subject, session family, issuer, audience, token type, issued-at, expiration and token ID. Protected requests check current account status and a live database session. Rotation stores SHA-256 digests of opaque random refresh secrets. A reused rotated token revokes its family, including access tokens tied to that family. Concurrent writers lock the account row before evaluating token or login state. Five failed logins lock an account for 15 minutes and revoke its sessions. Login failures share a generic response. Argon2id defaults to 64 MiB, three iterations and one lane. See the adjustable limits in [.env.example](.env.example).

**Authorization.** The `0002` migration seeds six roles and their explicit grants. Use dependencies in `app/auth/access.py` for server-side permission and role checks. For factory resources also apply the factory-scope dependency and constrain list queries to permitted factories. Only the platform administrator has global factory access. Other users have an empty factory scope until assignments exist. Authentication audit rows record event type, account, time, request ID, peer IP and a coarse client category.

**First administrator.** From a trusted terminal with the intended database selected and migrated, create a fresh account using an unused email.

```powershell
.\.venv\Scripts\python.exe -m app.auth.bootstrap --email admin@example.org --name "Platform Administrator"
```

The CLI prompts privately for the password and confirmation. It serializes bootstrap attempts and refuses to create a second first administrator or elevate an existing self-registered account. Public registration always assigns Viewer. Email delivery, password recovery, MFA, factory assignment management and business data APIs are later milestones.

**Verification.** The real PostgreSQL tests exercise migrations, registration, lockout, session races, revocation, permission checks and audit records. From the repository root, `npm run test:auth-browser` runs Chrome against temporary local Vite, FastAPI and PostgreSQL instances. Install the backend test extra and frontend dependencies first. Use `ORAF_BROWSER_PATH` for an alternative Chromium executable. Docker must be running.

## Sessions and transactions

The application lifespan owns one `Database` per configured application. SQLAlchemy creates connections on demand, validates pooled connections on checkout and disposes the engine at shutdown. A worker can use up to `DB_POOL_SIZE + DB_MAX_OVERFLOW` connections. Budget for all workers and for migrations.

Future request handlers can type a parameter as `session: SessionDep` from `app.db.session`. FastAPI supplies a new `AsyncSession` per request. Use `async with session.begin():` for a unit of work or explicitly commit changes. Unfinished transactions roll back on exit, including exceptions, and the dependency closes the session. Never share a session across concurrent tasks. A request requiring a session receives 503 when the database is unconfigured.

## Migrations

Alembic reads the same validated settings as the application and uses an independent asynchronous connection without pooling. Startup never applies migrations. The baseline revision `0001` creates only Alembic's version bookkeeping. Execute these commands from `backend/` with the intended database selected.

```powershell
.\.venv\Scripts\python.exe -m alembic history
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic current
.\.venv\Scripts\python.exe -m alembic check
```

For future schema changes, derive mapped classes from `app.db.base.Base`. Import their modules in `migrations/env.py` so `Base.metadata` includes them. Give check constraints a short explicit name. Shared metadata supplies the table prefix and names indexes, primary keys, unique constraints and foreign keys.

Generate a candidate only after editing the models.

```powershell
.\.venv\Scripts\python.exe -m alembic revision --autogenerate -m "describe the schema change"
.\.venv\Scripts\python.exe -m alembic upgrade head --sql
```

Review the generated file in `migrations/versions/`, especially renames, drops, defaults, data backfills and downgrade behavior. Test the upgrade on a disposable database, review the SQL and verify `current` and `check` before deployment. Apply reviewed revisions using an explicit `upgrade head` operation.

## Request handling

- `app/main.py` provides `create_app(settings)` for isolated application instances and a settings-aware Uvicorn entry point. Lifespan startup and shutdown manage readiness and logging.
- `app/api/v1/router.py` mounts the health router at the server root. Register future business routers on `v1` so they inherit the configured prefix and version. Response models live in `app/schemas/`.
- `app/core/config.py` validates settings. `app/core/logging.py` emits UTC application logs with level and request ID. The built-in entry point disables raw Uvicorn access logs to avoid recording sensitive query parameters.
- `app/middleware/request_context.py` accepts one `X-Request-ID` of 1â€“64 ASCII characters starting with a letter or digit. Subsequent characters may also include `.` `_` `:` and `-`. Missing, duplicate or malformed IDs are replaced by a UUIDv4. The effective ID is available on `request.state.request_id`, in application logs and in the response header. Use opaque identifiers with no sensitive data.
- `app/core/exceptions.py` returns JSON errors for HTTP failures, invalid requests (422), rejected preflights (400) and unexpected errors (500). Validation details identify the source and error type. Unexpected errors log the exception class without request bodies, exception messages or tracebacks. A failure after headers have been sent cannot replace an in-flight response.

A request to an unknown path with `X-Request-ID: check-42` returns HTTP 404 with this body.

```json
{"code":"http_error","message":"Not Found","request_id":"check-42","details":[]}
```

## Tests and code quality

Run from `backend/` with the `test` extra installed. Unit tests use isolated settings and HTTPX against the ASGI application in memory.

```powershell
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m compileall -q app migrations tests
.\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m pytest -q -m "not integration"
```

The PostgreSQL suite needs a running Docker engine with permission to use the Docker CLI. It starts its own temporary PostgreSQL 17 container with a generated password, a loopback-only ephemeral port and in-memory storage. It uses no developer database URL or Compose volume. The fixture stops and auto-removes its container after the run.

```powershell
.\.venv\Scripts\python.exe -m pytest -q -m integration --postgres
.\.venv\Scripts\python.exe -m pytest --postgres --cov=app --cov-report=term-missing
```

Without `--postgres`, selected integration tests are reported as skipped. With the option enabled a Docker startup failure fails the run. Coverage includes branches.

## Backend container

Use a BuildKit-capable engine and run from `backend/`. After the local PostgreSQL block has started the database, use the Compose network and service hostname inside Docker. Stop any local Uvicorn instance using port 8000 first.

```powershell
docker build -t oraf-yolo-backend:b3 .
# For this local container run. Use a persistent secret store for deployment.
$env:ORAF_JWT_SIGNING_KEY = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
$containerUrl = "postgresql+asyncpg://oraf:$($env:POSTGRES_PASSWORD)@postgres:5432/oraf_dev"
$hostUrl = $env:ORAF_DATABASE_URL
try {
    $env:ORAF_DATABASE_URL = $containerUrl
    docker run --rm --read-only --network oraf-yolo-dev_default -e ORAF_DATABASE_URL -e ORAF_JWT_SIGNING_KEY oraf-yolo-backend:b3 python -m alembic upgrade head
    if ($LASTEXITCODE -ne 0) { throw "Migration failed" }
    docker run --rm --read-only --network oraf-yolo-dev_default -e ORAF_DATABASE_URL -e ORAF_JWT_SIGNING_KEY -p 127.0.0.1:8000:8000 oraf-yolo-backend:b3
} finally {
    $env:ORAF_DATABASE_URL = $hostUrl
}
```

The image uses Python 3.13 slim, UID/GID 10001, runtime dependencies, application and migration sources, and a liveness health check. It defaults to production with no cross-origin access. It listens on `0.0.0.0` inside the container and the example publishes only to host loopback. A production deployment can supply an external database URL and run the same migration command as a separate job.

## Troubleshooting

- **503 with `not_configured`**. Set `ORAF_DATABASE_URL` in the server process or `backend/.env`, then restart the API.
- **503 with `unavailable`**. Check `docker compose ps`, `pg_isready` and the port mapping. Use `127.0.0.1` from the host or `postgres` from the Compose network. Check credentials, TLS and pool saturation without printing the URL.
- **Password changes**. PostgreSQL initializes credentials only on first use of an empty volume. Restore the matching password or perform an authorized role password change. Changing the local password file alone cannot change an existing role.
- **Port conflict**. Change `POSTGRES_PORT` and the host URL together. The internal PostgreSQL port stays 5432.
- **Revision mismatch**. Run `alembic history` and `alembic current` against the intended database, then apply the reviewed migration. Readiness checks connectivity only.
# Factory hierarchy (B4)

The facility model is `Factory -> Building -> Floor -> Zone`. Child codes are unique within their parent; factories have globally unique codes. Resources are archived instead of deleted so future operational records can retain their references. Migration `0003` adds these tables, factory memberships, a domain audit table and the B4 permission assignments. Upgrade with `alembic upgrade head`; downgrade to `0002` removes B4 tables while retaining permission catalog rows.

All endpoints are under `/api/v1` and require a B3 access token:

| Resource | Routes |
| --- | --- |
| Factories | `GET/POST /factories`, `GET/PATCH/DELETE /factories/{id}` |
| Buildings | `GET/POST /factories/{factory_id}/buildings`, `GET/PATCH/DELETE /buildings/{id}` |
| Floors | `GET/POST /buildings/{building_id}/floors`, `GET/PATCH/DELETE /floors/{id}` |
| Zones | `GET/POST /floors/{floor_id}/zones`, `GET/PATCH/DELETE /zones/{id}` |
| Memberships | `GET/POST /factories/{factory_id}/members`, `PATCH /factories/{factory_id}/members/{user_id}` |

List endpoints return `{items,total,limit,offset}`. Factory lists accept `q`, `status`, `sort`, `limit` and `offset`; child lists accept pagination, and zone lists accept `zone_type` and `status`. DELETE archives a resource. Membership PATCH deactivates or reactivates an assignment.

`super_admin` has global scope. Every other role needs an active `factory_memberships` row for every requested resource; permission grants are then checked independently. Factory creation is reserved for `super_admin`, and assigning a member never grants a role. `factory_admin` can manage assigned factory hierarchy and memberships; `safety_manager`, `safety_officer`, `operator` and `viewer` have facility read access consistent with their B3 roles. `operator` and `viewer` cannot manage facilities. Unassigned UUIDs return 404 after permission checks to avoid exposing resource existence.

Factory-domain changes are written to `domain_audit_events` with actor, action, resource type/id, timestamp and non-sensitive metadata. Authentication events remain in `auth_events`.

When `VITE_DEMO_MODE=true` (default), the existing browser-only facility demo remains active. Set it to `false` to use the authenticated B3 API. The connected screen loads the authorized hierarchy and supports create, rename, archive and membership assignment/deactivation. Membership assignment requires an existing active user UUID; role assignment remains in the B3 user administration workflow.

# Camera management (B5)

Migration `0004` adds `cameras` and `camera_connections`. Each camera belongs to one B4 factory and one zone; create and reassignment resolve the zone's floor/building/factory on the server and reject cross-factory changes. Camera codes are globally unique. Camera type is one of `fixed`, `dome`, `bullet`, `ptz`, `thermal`, or `other`. Operational state (`active`, `inactive`, `maintenance`, `archived`), enabled state, and connectivity (`unknown`, `online`, `offline`) are separate fields. New cameras start as enabled with connectivity `unknown`; B5 does not probe streams.

Routes under `/api/v1`:

| Method and route | Permission | Behavior |
| --- | --- | --- |
| `GET /cameras` | `cameras.read` | Search, sort, paginate, and filter by factory, building, floor, zone, type, operational/connectivity state, and enabled state. |
| `POST /cameras` | `cameras.manage` | Register in an accessible active zone. |
| `GET /cameras/{id}` | `cameras.read` | Retrieve scoped metadata. |
| `PATCH /cameras/{id}` | `cameras.manage` | Update metadata or assign another zone in the same authorized factory. |
| `DELETE /cameras/{id}` | `cameras.manage` | Archive and disable; the row is retained. |
| `PATCH /cameras/{id}/enabled` | `cameras.manage` | Enable or disable without changing connectivity. |
| `GET /cameras/{id}/health` | `cameras.read` | Return enabled, operational and honest connectivity state plus last check time. |
| `GET/PATCH /cameras/{id}/connection` | `cameras.configure` | Read safe connection metadata or configure it. Secret ciphertext is omitted. |
| `PATCH /cameras/{id}/connection/credentials` | `cameras.configure` | Replace credentials without returning or auditing their value. |

`super_admin` and assigned `factory_admin` users receive `cameras.manage` and `cameras.configure`. Existing reader roles retain `cameras.read`; viewers and operators receive no camera write permissions. Every camera detail or mutation checks active B4 factory membership in addition to the role permission. Connection configuration access is separately restricted by `cameras.configure` because host and path disclose internal network information.

Connection protocols are `rtsp`, `onvif`, `http_snapshot`, and `custom`. The API accepts hostname/IP, port, path/source references, timeout, a credential reference, and safe metadata. It rejects full URLs and secret-like metadata keys. Credential input is a transient `SecretStr`; AES-GCM uses a fresh 96-bit nonce and the camera UUID as authenticated additional data. The database stores only base64 nonce+ciphertext. The application response exposes only a boolean indicating whether credentials are configured. There is no hardcoded key or fallback. Generate a 32-byte key with `python -c "import base64,secrets; print(base64.urlsafe_b64encode(secrets.token_bytes(32)).decode())"`, provide it as `ORAF_CAMERA_ENCRYPTION_KEY` through a secret manager, and never commit it. Without a key, camera metadata remains usable, but requests that set credentials return 503. Back up the key separately; losing it makes stored credentials unrecoverable. Replace credentials through the credentials endpoint after rotating a device password.

The internal worker function `app.services.camera_health.report_connectivity` is the only B5 status update interface. It rejects naive/future/stale timestamps and unsafe diagnostic codes; there is no public endpoint that can mark a camera online. Diagnostic codes remain internal and are not returned in ordinary camera responses. No RTSP decode, ONVIF probe, live preview, or inference is implemented.

With `VITE_DEMO_MODE=false`, the existing camera route uses the authenticated API for inventory, registration, edits, zone assignment, operational state, enable/disable, archival, filters, pagination and safe connection configuration. Secret form input exists only in component memory and is cleared on save or close. Demo mode retains its original local records and actions. Run the usual backend tests, `npm run lint`, `npm run typecheck`, `npm run test:routes`, `npm run test:interactions`, and `npm run build`. PostgreSQL integration and browser runs require Docker as described above.

# Alerts and notifications database foundation (B7.1)

Migration `0006` follows `0005` and creates `alerts`, `notifications` and `user_notification_preferences`. Alerts reference exactly one detection or incident, carry factory scope, lifecycle actor/timestamp columns, and are protected by severity, priority, status and source constraints. Partial unique indexes prevent more than one alert per detection or incident, including concurrent inserts. Notifications are tied to a recipient, alert and matching factory; a recipient/event UUID pair is unique. User preferences are unique per user and factory and currently cover in-app enablement and a minimum severity only.

The permission catalog preserves `alerts.read` and `alerts.manage` and adds `alerts.acknowledge`, `alerts.escalate`, `alerts.assign`, `alerts.resolve` and `alerts.close`. `super_admin`, `factory_admin` and `safety_manager` receive all five action permissions. `safety_officer` receives acknowledge, escalate and resolve. `operator` receives acknowledge. `viewer` receives none. Existing `alerts.manage` grants are retained for compatibility; subsequent lifecycle endpoints must treat it as a legacy acknowledgement/escalation grant only, not as assignment, resolution or closure authorization.

B7.1 establishes persistence and permissions only. It does not yet generate alerts, fan out notifications, expose alert or notification APIs, or deliver email, SMS, browser push, or provider notifications. A downgrade below `0006` removes these tables and their data, including alerts, notifications and preferences; back up operational data before using that downgrade in an environment that contains records.

## Secure evidence storage (B8.1)

Migration `0008` adds an `evidence` table with factory-scoped incident and detection foreign keys, lifecycle checks, upload expiry, and indexes for factory, status, source, uploader, and creation time. Composite source foreign keys prevent evidence from referencing an incident or detection in another factory. Evidence is archived through a status transition and is never physically deleted by the API. `evidence.read` and `evidence.manage` use the existing permission grants and role catalog.

Revision `0009` requires exactly one source per evidence record. Before upgrading a populated `0008` database, review the rows returned by the following query and reconcile their sources using the investigation records.

```sql
SELECT id, factory_id, incident_id, detection_id
FROM evidence
WHERE (incident_id IS NULL) = (detection_id IS NULL);
```

PostgreSQL validates existing rows during upgrade. Conflicting rows cause the migration transaction to roll back without changing their data. Schedule validation during a maintenance window on larger tables. Downgrading to `0008` drops only the new constraint.

The API uses a private S3-compatible bucket when `ORAF_EVIDENCE_STORAGE_PROVIDER=s3`. Set `ORAF_EVIDENCE_S3_BUCKET` and `ORAF_EVIDENCE_S3_REGION`. An endpoint URL can point to a compatible service. Credentials may be supplied as `ORAF_EVIDENCE_S3_ACCESS_KEY_ID` and `ORAF_EVIDENCE_S3_SECRET_ACCESS_KEY`, or obtained from the AWS workload identity chain. Never put credentials in a checked-in file. Configure the bucket with all four S3 Block Public Access controls enabled and a non-public bucket policy. The readiness response checks these controls and reports object storage independently from PostgreSQL. When the provider is disabled, evidence endpoints return 503 and readiness reports `object_storage=not_configured`.

The runtime image installs the S3 SDK from the project dependency list. Uploads use short-lived presigned single-object PUT requests with an expected size, content type, and S3 SHA-256 checksum. Completion checks the stored size, S3-validated checksum, and the JPEG, PNG, WebP, MP4, or PDF signature before the row becomes available. S3-compatible services must support `ChecksumSHA256` on PUT and checksum-enabled HEAD requests. The API fails closed when checksum metadata is missing. It reads only an initial byte range for signature inspection and does not parse or execute uploaded files.

Routes under `/api/v1`:

| Method and route | Permission | Behavior |
| --- | --- | --- |
| POST `/evidence/uploads` | `evidence.manage` | Validate upload metadata and return a private presigned upload URL with required headers. |
| POST `/evidence/{id}/complete` | `evidence.manage` | Verify stored size, checksum, and file signature. Completion is idempotent. |
| GET `/evidence` | `evidence.read` | Paginate factory-scoped records with source, category, state, date, and uploader filters. |
| GET `/evidence/{id}` | `evidence.read` | Return safe evidence metadata. Internal object keys are omitted. |
| POST `/evidence/{id}/download-url` | `evidence.read` | Issue a short-lived private download URL for available evidence and audit its issuance. |
| PATCH `/evidence/{id}/archive` | `evidence.manage` | Archive an available record without deleting its object. |
| PUT `/evidence/{id}/incident` | `evidence.manage` | Reassign incident evidence within the same authorized factory. Detection evidence returns 409. |
| DELETE `/evidence/{id}/incident` | `evidence.manage` | Returns 409 if removal would leave evidence without a source. Already unlinked detection evidence is unchanged. |

Set `ORAF_EVIDENCE_UPLOAD_URL_EXPIRATION` and `ORAF_EVIDENCE_DOWNLOAD_URL_EXPIRATION` to values from 60 to 3600 seconds. `ORAF_EVIDENCE_MAX_UPLOAD_SIZE_BYTES` defaults to 100 MiB and is capped at 1 GiB. A browser that uploads directly to storage also needs bucket CORS rules for the frontend origin, PUT, `Content-Type`, and `x-amz-checksum-sha256`. Configure those rules narrowly because they are separate from API CORS.

Pending uploads expire and cannot be downloaded. Their presigned URLs expire independently. This milestone does not run a background object cleanup worker, antivirus scanner, or quarantine workflow. Failed verification leaves an inaccessible private object for controlled operator cleanup. Schedule that cleanup only after reviewing audit records. Object storage is external to PostgreSQL transactions, so a storage upload can finish even if the client loses its completion response. Retrying completion is safe. Keep bucket lifecycle retention and backups aligned with evidence archival requirements.
