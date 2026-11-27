# E2E Test Execution Guide (Playwright in Docker)

This directory contains the automated End-to-End (E2E) test suite for **Cloud Radio ALOM**, built with **Playwright** and **TypeScript**, and designed to run **100% inside Docker** via `docker-compose.yml`.

---

## 1. Prerequisites

1. **Active Docker Stack**:
   The application stack (`db`, `redis`, `icecast`, `backend`, `frontend`) must be running:
   - Frontend: `http://localhost:3000`
   - Backend API: `http://localhost:8000`
   ```bash
   docker compose up -d
   ```
2. **No Host Node.js Required**:
   All Playwright dependencies and Chromium binaries are packaged inside the `playwright-tests` Docker image (`mcr.microsoft.com/playwright:v1.49.0-jammy`).

---

## 2. Environment Variables (`.env`)

The container reads variables from the root `.env` file (with safe defaults for local Docker development):

| Variable | Default | Description |
|---|---|---|
| `E2E_BASE_URL` | `http://localhost:3000` | Frontend URL under test |
| `E2E_API_URL` | `http://localhost:8000` | Backend REST API URL |
| `E2E_USERNAME` | `admin` | Default administrator username |
| `E2E_PASSWORD` | `admin` | Default administrator password |
| `E2E_PIN` | `1234` | 4-digit PIN for Lock Screen unlock |

---

## 3. Build & Run Inside Docker

### Build the Playwright E2E image
```bash
docker compose --profile e2e build playwright-tests
```

### Run the full E2E suite
```bash
docker compose --profile e2e run --rm playwright-tests
```

### Run a specific test file
```bash
docker compose --profile e2e run --rm playwright-tests tests/01-auth-and-lock.spec.ts
```

### Run tests matching a grep pattern
```bash
docker compose --profile e2e run --rm playwright-tests --grep "Lock Screen"
```

---

## 4. Test Suite Inventory

| Spec File | Coverage |
|---|---|
| `tests/01-auth-and-lock.spec.ts` | Invalid login rejection, admin login, reload session persistence, Lock Screen, PIN `1234` unlock, password unlock, logout |
| `tests/02-studio-layout-and-ws.spec.ts` | 3-panel studio layout, `/ws/status` `CONNECTED` indicator, left/center tab switching, zero page errors |
| `tests/03-playback-and-queue.spec.ts` | Transport controls (`Play`, `Pause`, `Stop`, `Next`, `Prev`), `/api/status`, queue clear & `/api/queue` |
| `tests/04-library-and-playlists.spec.ts` | Music Library tab & `/api/library/tracks`, Saved Playlists create/list/delete lifecycle |
| `tests/05-cartwall-voicetrack-teaser.spec.ts` | Cart Wall rendering, Voice Tracks & Teaser tabs, authenticated API checks |
| `tests/06-scheduler.spec.ts` | Scheduler event create, UI visibility, update, and cleanup |
| `tests/07-settings-and-admin.spec.ts` | Admin Panel user list + all 14 Settings drawer panels without 5xx or JS errors |
| `tests/08-security-regression.spec.ts` | Health check & security regression checks (Path Traversal, `/api/auth/me` 401, refresh token rejection) |

---

## 5. Reports, Screenshots & Traces

Test artifacts are persisted to the host via mounted volumes in `docker-compose.yml`:

- **HTML Report:** `UAT/playwright-e2e/playwright-report/index.html`
- **JSON Summary:** `UAT/playwright-e2e/test-results/results.json`
- **Failure Screenshots / Videos / Traces:** `UAT/playwright-e2e/test-results/`

---

## 6. Troubleshooting

- **`ERR_CONNECTION_REFUSED` to `localhost:3000` or `localhost:8000`:**
  Verify that `docker compose ps` shows `backend` (healthy) and `frontend` (running). The `playwright-tests` service uses `network_mode: "host"` so it connects directly to the host-published ports.
- **Permission denied writing `playwright-report/` or `test-results/`:**
  Ensure both directories exist and are writable on the host if Docker creates them as root.
