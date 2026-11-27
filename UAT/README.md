# UAT & Testing Suite — Cloud Radio ALOM

Este directorio centraliza **todas las suites de pruebas y scripts de diagnóstico** del proyecto, diseñadas para ejecutarse dentro de Docker mediante `docker-compose.yml`.

---

## Estructura de Carpetas

| Carpeta | Tecnología | Propósito | Perfil Docker | Guía |
|---|---|---|---|---|
| `backend-pytest/` | Python + Pytest + SQLite + `fakeredis` | Pruebas automatizadas de API/Backend aisladas de PostgreSQL y Redis reales | `tests` (`uat-tests`) | [backend-pytest/README.md](./backend-pytest/README.md) |
| `playwright-e2e/` | Playwright + TypeScript + Chromium | Pruebas End-to-End completas contra el stack activo (`localhost:3000` / `8000`) | `e2e` (`playwright-tests`) | [playwright-e2e/README.md](./playwright-e2e/README.md) |
| `legacy-scripts/` | Scripts Python + MP3 | Scripts históricos de diagnóstico de audio, parches y migraciones manuales | Manual | [legacy-scripts/README.md](./legacy-scripts/README.md) |

---

## Comandos Rápidos (100% Docker)

### 1. Ejecutar Pruebas de Backend (`backend-pytest`)
```bash
docker compose --profile tests build uat-tests
docker compose --profile tests run --rm uat-tests
```

### 2. Ejecutar Pruebas E2E (`playwright-e2e`)
Asegúrate de tener levantado el stack principal (`docker compose up -d`):
```bash
docker compose --profile e2e build playwright-tests
docker compose --profile e2e run --rm playwright-tests
```
