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
Asegúrate de tener levantado el stack principal (`docker compose up -d --build --wait backend frontend`):
```bash
docker compose --profile e2e build playwright-tests
docker compose --profile e2e run --rm playwright-tests
```

### 3. Validación Completa (Backend + E2E)
```bash
docker compose up -d --build --wait backend frontend && \
  docker compose --profile tests build uat-tests && docker compose --profile tests run --rm uat-tests && \
  docker compose --profile e2e build playwright-tests && docker compose --profile e2e run --rm playwright-tests
```

---

## Cobertura de Pruebas (`v2.3.0`)

### `backend-pytest/` (`109 passed`, `7 skipped`, `1 xfailed`, `2 xpassed`)
- **Core:** `test_auth.py`, `test_library.py`, `test_queue.py`, `test_websocket.py`
- **Fase 1 (Cue Points, Auto-Trim & PFL):** `test_cue_pfl.py`
- **Fase 2 (Auto-DJ Pro & Format Clocks):** `test_auto_dj_pro.py`
- **Fase 3 (Ad Scheduler & Proof of Performance):** `test_ads.py`
- **Fase 4 (Comandos Scheduler, Batch & Webhooks/Widgets):** `test_scheduler_commands_batch_webhooks.py`
- **Fase 5 (Multiband Broadcast DSP & FM Presets):** `test_multiband_dsp.py` (incluye micro-benchmark `< 2 ms/chunk`)
- **Hardening, Métricas & Latencia:** `test_metrics_hardening.py`, `test_scheduler_reorder_and_mic_latency.py`
- **Controladores, Segue Editor & Voice-Track Sync:** `test_controllers.py`, `test_segue_editor.py`, `test_voicetrack_sync.py`
- **Telemetría, Backup, Boletines, RDS & TuneIn:** `test_telemetry_backup.py`, `test_bulletins_rds_tunein.py`
- **UI Preferences (Tema, i18n & Tour):** `test_ui_preferences.py`
- **RBAC & Capability-Based Security:** `test_rbac_capabilities.py`
- **Broadcast & Studio Suite Fase 1–6:** `test_phase1_stability_security.py`, `test_phase2_performance_db.py`, `test_phase3_radioboss_engine.py`, `test_phase5_broadcast_tools.py`, `test_phase6_pro_broadcast.py`
- **Broadcast Pro Parity — Fase 1 (Multi-Encoder & HLS):** `test_phase7_multi_encoder_hls.py`
- **Broadcast Pro Parity — Fase 2 (Cabina en Vivo: Auto Intro, Overlay, Mic Bed):** `test_phase8_live_studio.py`
- **Broadcast Pro Parity — Fase 3 (BPM, Rotación, Smart Playlists y Duplicados):** `test_phase9_library_smart_autodj.py`
- **Broadcast Pro Parity — Fase 4 (Boletines RSS→TTS, `/embed` y Peticiones):** `test_phase10_bulletins_public_widget.py`
- **Fase 5 (Micrófono WebRTC Ultra-Baja Latencia & Fallback):** `test_phase11_webrtc_mic.py`
- **Fase 6 (Arquitectura Multi-Estación Multi-Tenant):** `test_phase12_multi_station.py`

### `playwright-e2e/tests/` (`46` pruebas E2E en 32 specs)
- **Core (`01`–`08`):** `01-auth-and-lock.spec.ts` a `08-security-regression.spec.ts`
- **Fase 1:** `09-cue-points-and-pfl.spec.ts`
- **Fase 2:** `10-auto-dj-pro.spec.ts`
- **Fase 3:** `11-ad-scheduler.spec.ts`
- **Fase 4:** `12-commands-batch-webhooks.spec.ts`
- **Fase 5:** `13-multiband-fx.spec.ts`
- **Métricas & Hardening:** `14-metrics-and-hardening.spec.ts`
- **Controladores de Estudio:** `15-studio-controllers.spec.ts`
- **Segue Editor:** `16-segue-editor.spec.ts`
- **Telemetría de Audiencia:** `17-audience-telemetry.spec.ts`
- **Boletines, RDS & TuneIn:** `18-bulletins-rds-tunein.spec.ts`
- **Tema Oscuro/Claro, i18n EN/ES & Tour Interactivo:** `19-theme-i18n-and-tour.spec.ts`
- **RBAC, Role Presets & Permisos Granulares:** `20-rbac-permissions.spec.ts`
- **Broadcast & Studio Suite Fase 1–6 (`21`–`26`):** `21-stability-hotkeys-and-confirmations.spec.ts`, `22-performance-and-canvas-waveform.spec.ts`, `23-radioboss-automation-parity.spec.ts`, `24-studio-workspace-dnd-and-queue.spec.ts`, `25-track-tool-segue-and-cartwall-v2.spec.ts`, `26-multitab-aux-requests-and-audit.spec.ts`
- **Broadcast Pro Parity — Fase 1 (`27`):** `27-multi-encoder-and-hls.spec.ts`
- **Broadcast Pro Parity — Fase 2 (`28`):** `28-live-studio-routing-and-bed.spec.ts`
- **Broadcast Pro Parity — Fase 3 (`29`):** `29-smart-playlists-bpm-duplicates.spec.ts`
- **Broadcast Pro Parity — Fase 4 (`30`):** `30-embed-widget-and-bulletins.spec.ts`
- **Fase 5 (`31`):** `31-webrtc-mic-fallback.spec.ts`
- **Fase 6 (`32`):** `32-multi-station.spec.ts`
