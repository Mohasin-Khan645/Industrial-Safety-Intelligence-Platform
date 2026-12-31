# ORAF-YOLO safety intelligence frontend

A React, TypeScript and Vite frontend scaffold for the ORAF-YOLO industrial safety platform. The workspace uses deterministic demonstration records and keeps camera, inference, database, realtime and object-storage integrations visibly disconnected.

## Run locally

```powershell
npm install
npm run dev
```

Copy `.env.example` to `.env.local`. Demo mode uses local records. For the connected inbox, set `VITE_DEMO_MODE=false` and `VITE_API_BASE_URL=/api`. Vite forwards `/api/` and `/health/` to the local backend at `127.0.0.1:8000`. Configure the backend to accept the frontend origin for authentication. In production, route these paths to FastAPI at the frontend origin. This allows factory preference updates with PUT under the existing backend CORS configuration.

## Checks

```powershell
npm run typecheck
npm run lint
npm run test:routes
npm run test:interactions
npm run build
```

`test:routes` renders every application and authentication route through the Vite module loader, checks the expected page title, and checks a restricted role route.

`test:interactions` exercises primary form, persistence, navigation, role-aware, and cross-module workflows in a DOM test environment.

The authentication browser suite uses Chrome and an isolated Docker PostgreSQL database. Run `npm run test:auth-browser` for cross-origin authentication. Set `$env:ORAF_TEST_SAME_ORIGIN = '1'` and run it again to exercise the Vite proxy, mobile notification inbox, individual and bulk reads, and factory preference persistence.

## Demo behavior

- The current role can be changed from the profile menu to preview navigation permissions. Backend authorization is still required for production access control.
- Dashboard and analytics totals are computed from shared incident, detection, camera, and facility records. The Today, 7 day, and 30 day views use fixed demonstration age buckets, not wall clock event data.
- Camera tiles are labelled interface previews. Enabling a camera changes its local configuration state, not its reported connection state. Connection tests do not send probes; stream credentials are not collected or displayed.
- Detection categories and model evaluation values are demonstration placeholders, not validated ORAF-YOLO experiment results. Sample camera frames and event boxes are labelled simulated.
- Evidence metadata is persisted locally with filename, type, size, and incident/camera links. File bytes are not uploaded or persisted, and downloads/previews need storage integration.
- CSV exports download local demonstration records. Model registry/configuration and workspace preferences are stored in this browser. PDF delivery, notification delivery, authentication, inference, camera streaming, and service health probes require connected services.
- Incident, alert, camera, user, facility, zone, and evidence changes share browser-persisted records and add local audit entries. These records are not authoritative audit or operational data.

The centralized API client is in `src/services/api.ts`; deterministic fixtures and mock service functions are in `src/services/mock.ts` and `src/data.ts`.

## Backend development

The FastAPI backend runs separately with Python 3.13 and PostgreSQL. Set `VITE_DEMO_MODE=false` to use real accounts. The default demo has local role previews. See the [database setup](backend/README.md#local-postgresql) and [connected frontend and first-admin instructions](backend/README.md#accounts-and-authorization).

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[test]"
.\.venv\Scripts\python.exe -m app.main
```

Open [Swagger UI](http://127.0.0.1:8000/docs) in development. The service exposes `/api/v1/` for metadata and `/health/live` for liveness. Follow the [PostgreSQL and Alembic setup](backend/README.md#local-postgresql) to enable database readiness at `/health/ready`. Without PostgreSQL, readiness returns HTTP 503.
# Factory and zone management

The B4 backend adds factory, building, floor and zone records plus factory-user memberships. Factory scope is enforced on every resource endpoint: `super_admin` is global, while all other users require active membership in each factory they access. The permission matrix, API routes, migration command and connected versus demo frontend behavior are documented in [backend/README.md](backend/README.md#factory-hierarchy-b4).

# Camera management

B5 adds secure camera metadata and configuration under B4 zones. Camera records begin with connectivity `unknown`; registration and enablement do not claim that a stream is online. Credentials use AES-256-GCM with `ORAF_CAMERA_ENCRYPTION_KEY`, and are never returned by the API. Configure the key only through a deployment secret store. Migration and API details are in [backend/README.md](backend/README.md#camera-management-b5).
