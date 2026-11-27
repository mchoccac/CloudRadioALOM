# Backend Pytest Suite (`UAT/backend-pytest`)

Suite de pruebas automatizadas de API y backend para **Cloud Radio ALOM** usando `pytest`, `pytest-asyncio`, `httpx` (`ASGITransport`), **SQLite** en disco temporal y **fakeredis**. Se ejecuta de forma autónoma dentro de Docker sin depender de los contenedores `db` ni `redis`.

---

## 1. Requisitos

- Imagen base del backend construida (`cloud-radio-alom-backend:v1.0.0`):
  ```bash
  docker build -t cloud-radio-alom-backend:v1.0.0 ./backend
  ```

---

## 2. Construcción y Ejecución en Docker

### Construir la imagen `uat-tests`
```bash
docker compose --profile tests build uat-tests
```

### Ejecutar toda la suite
```bash
docker compose --profile tests run --rm uat-tests
```

### Ejecutar un archivo específico
```bash
docker compose --profile tests run --rm uat-tests /uat/test_auth.py -v --tb=short --asyncio-mode=auto
```

---

## 3. Inventario de Archivos

| Archivo | Cobertura |
|---|---|
| `conftest.py` | Fixtures globales: parchea Redis (`fakeredis`), DB (`sqlite+aiosqlite`) y `_MockEngine` singleton |
| `test_auth.py` | Login, `/api/auth/me`, refresh token, lock/unlock, status de autenticación |
| `test_library.py` | Listado, paginación, búsqueda, actualización, borrado y estadísticas de librería |
| `test_queue.py` | Cola de reproducción: agregar, listar, reordenar, eliminar, limpiar |
| `test_websocket.py` | Pruebas de `/ws/status` (marcadas con `skip` para ejecución manual con lifespan completo) |
