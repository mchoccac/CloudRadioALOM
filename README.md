# Cloud Radio ALOM 🎧

[![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.111-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com)
[![Next.js](https://img.shields.io/badge/Next.js-14-000000?logo=next.js&logoColor=white)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=white)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5-3178C6?logo=typescript&logoColor=white)](https://typescriptlang.org)
[![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-4169E1?logo=postgresql&logoColor=white)](https://postgresql.org)
[![Redis](https://img.shields.io/badge/Redis-7-DC382D?logo=redis&logoColor=white)](https://redis.io)
[![Docker](https://img.shields.io/badge/Docker-2496ED?logo=docker&logoColor=white)](https://docker.com)
[![Tailwind CSS](https://img.shields.io/badge/Tailwind_CSS-3-06B6D4?logo=tailwind-css&logoColor=white)](https://tailwindcss.com)
[![PyAV](https://img.shields.io/badge/PyAV-13-9C27B0?logo=ffmpeg&logoColor=white)](https://pyav.org)
[![License](https://img.shields.io/badge/License-AGPL_v3-blue.svg)](https://www.gnu.org/licenses/agpl-3.0)

Software de automatización de radio web-based inspirado en ALOM.

---

## Stack Tecnológico

### Backend (Python)
| Tecnología | Versión | Propósito |
|---|---|---|
| **FastAPI** | 0.111 | Framework web asíncrono (REST + WebSockets) |
| **PyAV** | 13.1 | Decodificación de audio (FFmpeg bindings) |
| **NumPy** | 1.26 | Mezcla de audio, crossfading, DSP |
| **Mutagen** | 1.47 | Lectura de metadatos (ID3, FLAC, OGG, MP4) |
| **SQLAlchemy** | 2.0 | ORM asíncrono con PostgreSQL |
| **asyncpg** | 0.29 | Driver PostgreSQL asíncrono |
| **Redis** | 5.0+ | Cola de reproducción, Pub/Sub, caché |
| **python-jose** | 3.3 | JWT (autenticación) |
| **passlib** | 1.7 | Hashing de contraseñas (bcrypt) |
| **Uvicorn** | 0.30 | Servidor ASGI |
| **SoundFile** | 0.12 | Lectura/escritura de archivos WAV |

### Frontend (TypeScript)
| Tecnología | Versión | Propósito |
|---|---|---|
| **Next.js** | 14 (App Router) | Framework React con SSR/SSG |
| **React** | 18 | UI components |
| **TypeScript** | 5 | Tipado estático |
| **Tailwind CSS** | 3 | Estilos utilitarios |
| **Web Audio API** | — | Streaming de audio PCM vía WebSocket |
| **Framer Motion** | 11 | Animaciones (Vúmetro, transiciones) |
| **Lucide React** | — | Iconos SVG |
| **@dnd-kit** | 6 | Drag & drop (reordenar cola) |

### Infraestructura
| Tecnología | Propósito |
|---|---|
| **Docker / Docker Compose** | Contenedores y orquestación |
| **PostgreSQL 16** | Base de datos principal |
| **Redis 7** | Caché, colas, Pub/Sub |
| **ALSA / PulseAudio** | Audio del host (opcional) |

---

## Arquitectura

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                              Frontend (Next.js 14)                                       │
│  ┌──────────┐  ┌──────────────┐  ┌──────────┐  ┌───────────┐  ┌──────────────────┐      │
│  │Cart Wall │  │ Now Playing  │  │Scheduler │  │  Library  │  │  Auth / Lock     │      │
│  │(Jingles) │  │ + Playlist   │  │(Events)  │  │  Manager  │  │  Screen / Login  │      │
│  └──────────┘  └──────────────┘  └──────────┘  └───────────┘  └──────────────────┘      │
│       │               │               │              │                │                 │
│       └───────────────┼───────────────┴──────────────┘────────────────┘                 │
│                       │                                                                  │
│           ┌───────────┴──────────── WebSockets ──────────────────────────┐              │
│           │  /ws/status (JSON 10Hz)  │  /ws/audio (PCM binario)         │              │
│           │  /ws/mic (PCM desde browser)                                 │              │
│           └──────────────────────────┬───────────────────────────────────┘              │
│                                      │                                                   │
├──────────────────────────────────────┼───────────────────────────────────────────────────┤
│                    Backend (FastAPI)  │                                                   │
│  ┌────────────────────────────────────┴──────────────────────────────────────────────┐  │
│  │                           RadioEngine (PyAV + NumPy)                              │  │
│  │  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────────────┐       │  │
│  │  │PyAV      │ │NumPy     │ │ DSP FX   │ │Silence & │ │  Mic Mixer      │       │  │
│  │  │Decoders  │ │Mixer     │ │(EQ,Comp, │ │DTMF Det. │ │  (Browser Mic)  │       │  │
│  │  │          │ │Crossfade │ │ Limiter) │ │          │ │                 │       │  │
│  │  └──────────┘ └──────────┘ └──────────┘ └──────────┘ └──────────────────┘       │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
│       ▲                    ▲                    ▲                    ▲                   │
│       │ Pub/Sub (10Hz)     │ REST API           │ RPUSH/LPOP         │ dtmf:match        │
│       │                    │                    │                    │ dtmf:register     │
│       │                    │                    │                    │ dtmf:unregister   │
│  ┌────┴────────────┐  ┌───┴──────────────┐  ┌──┴──────────────┐  ┌──┴──────────────┐  │
│  │  Redis (Cache)  │  │  FastAPI Routes  │  │  PostgreSQL DB  │  │  DTMF Manager   │  │
│  │  • Queue (List) │  │  • /api/*        │  │  • Library      │  │  ┌────────────┐ │  │
│  │  • PubSub       │  │  • /api/auth/*   │  │  • Playlists    │  │  │DTMFDetector│ │  │
│  │  • Status       │  │  • /api/users/*  │  │  • Scheduler    │  │  │(Goertzel)  │ │  │
│  │                 │  │  • /api/settings │  │  • Cart Wall    │  │  └────────────┘ │  │
│  │                 │  │  • /api/library  │  │  • Users/Auth   │  │  ┌────────────┐ │  │
│  │                 │  │  • /api/playlists│  │  • Settings     │  │  │AudioLine   │ │  │
│  │                 │  │  • /api/cartwall │  │  • Logs         │  │  │Input       │ │  │
│  │                 │  │  • /api/scheduler│  │  • Royalty Logs │  │  │(Stream     │ │  │
│  │                 │  │  • /api/fx       │  │  • RSS Feeds    │  │  │ Remoto)    │ │  │
│  │                 │  │  • /api/auto-dj  │  │                 │  │  └────────────┘ │  │
│  │                 │  │  • /api/archive  │  │                 │  └─────────────────┘  │
│  │                 │  │  • /api/reports  │  │                                          │
│  │                 │  │  • /api/rss      │  │                                          │
│  │                 │  └─────────────────┘  │                                          │
│  └─────────────────┘                       └──────────────────────────────────────────┘
│                                                                                        │
│  ┌──────────────────────────────────────────────────────────────────────────────────┐  │
│  │  RSS Fetcher Worker (asyncio)                                                    │  │
│  │  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐  ┌────────────────────┐  │  │
│  │  │ HTTPX Async  │→│ XML Parser   │→│ Streaming    │→│ Indexación en      │  │  │
│  │  │ (fetch feed) │  │ (ElementTree)│  │ Download     │  │ Librería + Sched.  │  │  │
│  │  └──────────────┘  └──────────────┘  └──────────────┘  └────────────────────┘  │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### Pipeline de Audio

```
Archivo MP3/FLAC/WAV/OGG
        │
        ▼
  ┌─────────────┐
  │  PyAV       │  Decodificación → raw PCM float32
  │  Decoder    │
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  Mutagen    │  Lectura de metadatos (ID3, FLAC, OGG, MP4)
  │  Tags       │
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  NumPy      │  Crossfading (fade in/out, mix point)
  │  Crossfade  │  Mezcla de Voice Tracks & Ganancia (FileType)
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  DSP FX     │  • EQ paramétrico (bajos, medios, agudos)
  │  Pipeline   │  • Compresor (threshold, ratio, attack, release)
         │        │  • Limitador (ceiling, release)
  └──────┬──────┘  • Normalización de volumen (EBU R128)
         │
         ▼
  ┌─────────────┐
  │  Mic Mixer  │  Mezcla de micrófono del browser (WebSocket /ws/mic)
  │  (Ducking)  │  Ducking automático cuando el micrófono está activo
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  Silence    │  Detección de silencio → play_next, repeat, aux_playlist
  │  Detector   │
  └──────┬──────┘
         │
         ├───► ┌─────────────┐
         │     │  Icecast    │  Streaming AAC/MP3 a servidor externo Icecast/Shoutcast
         │     │  Client     │
         │     └─────────────┘
         ▼
  ┌─────────────┐
  │  PCM Stream │  Streaming S16LE 44100Hz estéreo vía WebSocket /ws/audio
  │  WebSocket  │  → Web Audio API en el browser
  └─────────────┘
```

### Detección DTMF en Tiempo Real (Audio Remoto)

```
Stream remoto (Icecast/HTTP live)
        │
        ▼
  ┌──────────────────┐
  │  AudioLineInput  │  Hilo worker independiente. Conecta, demux, decodifica
  │  (PyAV + Thread) │  y resamplea a PCM S16LE 44100Hz estéreo.
  └──────┬───────────┘
         │
         ├──────────────────────────────────────┐
         ▼                                      ▼
  ┌──────────────┐                      ┌──────────────┐
  │  relay_buffer │                      │ DTMFDetector │
  │  (Queue,      │                      │ (Goertzel)   │
  │   Float32)    │                      │              │
  └──────┬───────┘                      └──────┬───────┘
         │                                     │
         ▼                                     ▼
  ┌──────────────┐                      ┌──────────────┐
  │  RadioEngine  │                      │  ¿Match?     │
  │  (Mixer)      │                      │  secuencia   │
  └──────────────┘                      └──────┬───────┘
                                               │ Sí
                                               ▼
                                      ┌──────────────────┐
                                      │  Redis Pub/Sub   │
                                      │  dtmf:match      │
                                      └──────┬───────────┘
                                             │
                                             ▼
                                      ┌──────────────────┐
                                      │  Scheduler       │
                                      │  (escucha Redis) │
                                      │  → ejecuta evento│
                                      └──────────────────┘
```

El **AudioLineInput** corre en un hilo separado (`threading.Thread`) para no bloquear el Event Loop de FastAPI ni el hilo principal de audio del RadioEngine. Expone un buffer compartido (`relay_buffer`) con chunks PCM Float32 para que el RadioEngine pueda consumirlos y pasarlos por el pipeline DSP completo, permitiendo así la retransmisión del stream remoto.

### RSS Fetcher — Descarga Automática de Podcasts y Noticias

```
Feed RSS (URL configurada en BD)
        │
        ▼
  ┌──────────────────┐
  │  HTTPX Async     │  GET asíncrono con timeouts estrictos
  │  (fetch XML)     │  (conexión: 10s, lectura: 60s)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  XML Parser      │  Soporte RSS 2.0 y Atom
  │  (ElementTree)   │  Extrae guid, title, enclosure url
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  ¿guid nuevo?    │──No──→ Saltar (anti-repetición)
  └──────┬───────────┘
         │ Sí
         ▼
  ┌──────────────────┐
  │  Streaming       │  Descarga por bloques de 1MB
  │  Download        │  (no satura RAM)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Limpiar         │  Eliminar episodio anterior
  │  anterior        │  (retención: solo el más reciente)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Indexar en      │  Mutagen para metadatos
  │  Librería        │  → music_tracks (BD)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Actualizar      │  Si el feed está vinculado a un
  │  Scheduler       │  target_event_id, actualizar filename
  └──────────────────┘
```

### RSS Feed Manager — Parámetros y Funcionamiento

El **RSS Feed Manager** no descarga el XML del feed como tal (el RSS XML solo es el índice). Lo que hace es:

1. **Lee el XML del feed** (lista de episodios)
2. **Busca un `<enclosure url="...">`** dentro del episodio más reciente
3. **Descarga el archivo de audio** al que apunta ese `enclosure` (generalmente un MP3)
4. **Lo indexa** en tu librería de música como si fuera un track más

---

#### 📝 Parámetros del formulario (los que ves en el frontend)

| Campo | Tipo | ¿Qué espera? | ¿Por defecto? |
|---|---|---|---|
| **`name`** | `string` | Un nombre descriptivo para identificar el feed | *(obligatorio)* |
| **`url`** | `string` | La URL del **XML** del feed RSS (NO del audio) | *(obligatorio)* |
| **`file_type`** | `"Podcast" \| "News"` | Cómo clasificar el contenido en la librería | `"Podcast"` |
| **`enabled`** | `boolean` | Si el worker debe verificar este feed automáticamente | `true` |
| **`check_interval_minutes`** | `integer` | Cada cuántos minutos revisar si hay nuevos episodios | `15` |
| **`target_event_id`** | `string \| null` | UUID de un evento del Scheduler al que vincularlo | `null` |

---

#### 🔧 ¿Qué hace el sistema internamente? (el proceso completo)

Cuando haces clic en **⚡ Check Now** (o el worker automático se ejecuta):

```
1. Toma la URL del feed → https://podcasts.files.bbci.co.uk/p02pc9v6.rss

2. Descarga el XML (HTTP GET asíncrono con timeout de 10s conexión + 60s lectura)

3. Parsea el XML (soporta RSS 2.0 y Atom)

4. Busca el episodio MÁS RECIENTE por fecha

5. De ese episodio, extrae:
   ┌─────────────────────────────────────────────────┐
   │ • <guid>        → Identificador único            │
   │ • <title>       → Título del episodio            │
   │ • <enclosure>   → ¡LA CLAVE!                     │
   │     url="https://.../episodio.mp3"               │
   │     type="audio/mpeg"                            │
   └─────────────────────────────────────────────────┘

6. Compara el <guid> con el último que ya descargó
   → Si es el mismo → "Sin nuevos episodios" (anti-repetición)
   → Si es nuevo → CONTINÚA

7. Descarga el audio por STREAMING (bloques de 1MB)
   Guarda en: /audio/rss/NombreFeed_Guid_Timestamp.mp3

8. Limpia el episodio ANTERIOR (solo conserva el más reciente)
   → Borra el .mp3 viejo del disco
   → Borra el registro viejo de music_tracks

9. Indexa el nuevo audio en la librería:
   → music_tracks.artist = nombre del feed
   → music_tracks.title = título del episodio
   → music_tracks.genre = "Podcast" o "News"
   → Lee duración, bitrate, sample rate con Mutagen

10. Si vinculaste el feed a un evento del Scheduler:
    → Actualiza el filename del evento para que apunte al nuevo .mp3
```

---

#### 🧠 ¿Qué formato de AUDIO acepta?

El sistema adivina la extensión según esta tabla (del código en `rss_fetcher.py`):

| MIME type | Extensión | ¿Soportado? |
|---|---|---|
| `audio/mpeg` | `.mp3` | ✅ **Más común en podcasts** |
| `audio/wav` | `.wav` | ✅ |
| `audio/ogg` | `.ogg` | ✅ |
| `audio/flac` | `.flac` | ✅ |
| `audio/mp4` / `audio/x-m4a` | `.m4a` | ✅ |
| `audio/aac` | `.aac` | ✅ |
| `audio/opus` | `.opus` | ✅ |

**Si no detecta el tipo** → asume `.mp3` por defecto.

También detecta la extensión desde la URL misma (ej. si la URL termina en `.mp3`).

---

#### ❌ ¿Qué pasa si el feed NO tiene enclosure de audio?

El sistema responde:
```json
{
  "status": "error",
  "message": "El ítem más reciente no tiene audio (enclosure)",
  "new_episode": false
}
```

Esto pasa si el feed es solo texto (como un blog normal sin podcast adjunto).

---

#### 🆚 Diferencias clave que quizás no sabías

| Tú podrías pensar... | pero en realidad... |
|---|---|
| "El RSS Manager descarga el XML" | ❌ El XML es solo el **índice**. Descarga el **audio** al que apunta el XML |
| "Cualquier feed RSS funciona" | ❌ **Solo feeds que tengan** `<enclosure url="...mp3">`. Feeds de texto plano no sirven |
| "Guarda todos los episodios históricos" | ❌ **Solo conserva el ÚLTIMO**. Cuando llega uno nuevo, borra el anterior |
| "El audio se queda en `/audio/rss/` no más" | ❌ También lo **indexa en la librería** (`music_tracks`) y puede **vincularlo al Scheduler** |
| "El worker revisa cada N minutos exactos" | ❌ Revisa **cada 60 segundos** si algún feed necesita revisión según su `check_interval_minutes` |

---

#### 📊 Ejemplo con BBC Witness History

El feed `https://podcasts.files.bbci.co.uk/p02pc9v6.rss` es **ideal** porque:

- ✅ Tiene `<enclosure url="https://...mp3">` con audio real
- ✅ Tiene `<guid>` únicos por episodio
- ✅ Tiene `<pubDate>` para ordenar episodios
- ✅ El MP3 suele durar ~9 minutos (tamaño ~5-8 MB)
- ✅ Es un podcast real de BBC con metadatos completos

**Cuando lo pruebes, verás algo como:**
```
Nuevo episodio: "The Vietnam War: The fall of Saigon"
↓
Descargando: https://mp3...bbc...mp3 → /audio/rss/BBC_Witness_History_guid.mp3
↓
Indexado: artist="BBC Witness History", title="The Vietnam War...", duration=540s
```

---

### Rendimiento y Gestión de Sesiones

Para garantizar que la emisión de audio (streaming PCM) no se vea interrumpida por operaciones pesadas de CPU:

- **Validación de contraseñas asíncrona:** El algoritmo de hashing de contraseñas (Bcrypt) es intencionalmente lento para evitar ataques de fuerza bruta. Para evitar que esto bloquee el *Event Loop* principal de FastAPI (y por ende, detenga el flujo del WebSocket de audio), todas las validaciones de contraseñas (`login`, `unlock`) se ejecutan en un **Threadpool Executor** en segundo plano (`asyncio.to_thread`).
- **Uso de Pantalla de Bloqueo (Lock Screen):** Se recomienda a los operadores utilizar la función de bloqueo rápido (Lock/Unlock) mediante PIN de 4 dígitos para pausas cortas, en lugar de cerrar la sesión (`Logout`). El cierre de sesión destruye el árbol de componentes de React y fuerza un recargo completo de la interfaz, lo cual satura el hilo principal del navegador durante unos cientos de milisegundos y puede ocasionar tartamudeos (stutter) en el buffer de reproducción del *AudioWorklet*. El Lock Screen actúa como un overlay visual (capa superior) que mantiene el reproductor activo y fluido en el fondo.
- **Seguridad del Lock Screen:** Incorpora rate-limiting almacenado en `localStorage`. Si un usuario introduce el PIN/contraseña incorrectamente 6 veces, se activa un bloqueo temporal de 30 segundos, escalando a 60 segundos en reincidencias, previniendo así intentos de fuerza bruta, incluso si se refresca la página web.

### Auto-DJ Inteligente (Playlist Generator Pro)

Para asegurar que la radio nunca se quede en silencio sin intervención humana, el backend incorpora un worker en segundo plano integrado nativamente en el ciclo de vida (Lifespan) de FastAPI.

- **Monitoreo Atómico:** El worker consulta la longitud de la cola en **Redis** (`LLEN radio_queue`) cada 2 segundos.
- **Inyección por Umbral:** Si la cola cae por debajo de un límite configurable (ej. 3 pistas), el generador inyecta pistas nuevas automáticamente.
- **Reloj de Formato (Format Clock):** Las canciones no se eligen al azar puro. Siguen un patrón de rotación de categorías (ej. `A, B, C`) dictado por el administrador.
- **Lógica Anti-Repetición (Selección Fría):** Para la categoría en turno, el motor consulta PostgreSQL y selecciona las 15 pistas que más tiempo llevan sin sonar (`ORDER BY last_played ASC`), escogiendo aleatoriamente una de ellas. Acto seguido, hace un `commit()` a la base de datos para marcarla como reproducida, garantizando rotación constante.

---

## Inicio Rápido

### 1. Variables de Entorno

Copia el archivo `.env.example` a `.env` y ajusta los valores:

```bash
cp .env.example .env
```

Variables disponibles:

| Variable | Default / Ejemplo | Descripción |
|---|---|---|
| `NODE_ENV` | `development` | Modo de entorno (`development` para hot-reload o `production`) |
| `TZ` | `America/Guatemala` | Zona horaria del contenedor para programación y logs |
| `POSTGRES_USER` | `alom` | Usuario de PostgreSQL |
| `POSTGRES_PASSWORD` | `alom_password` | Contraseña de PostgreSQL |
| `POSTGRES_DB` | `cloud_radio_alom` | Nombre de la base de datos PostgreSQL |
| `DB_HOST` | `db` | Host o nombre del servicio de base de datos en Docker |
| `DB_PORT` | `5432` | Puerto de PostgreSQL |
| `REDIS_HOST` | `redis` | Host o nombre del servicio de Redis en Docker |
| `REDIS_PORT` | `6379` | Puerto de Redis |
| `STREAM_HOST` | `0.0.0.0` | Host de enlace para la API del backend |
| `STREAM_PORT` | `8000` | Puerto de la API del backend y WebSockets |
| `AUDIO_DIR` | `/audio` | Directorio de archivos de audio dentro del contenedor |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | URL pública de la API REST para el frontend |
| `NEXT_PUBLIC_WS_URL` | `ws://localhost:8000/ws/status` | URL pública del WebSocket de estado para el frontend |
| `WATCHPACK_POLLING` | `true` | Habilita polling para recarga en caliente del frontend en Docker |
| `ICECAST_PORT` | `8080` | Puerto HTTP del servidor Icecast |
| `ICECAST_PASSWORD` | `hackme` | Contraseña de emisión de Icecast (source, relay y admin) |
| `ICECAST_MAX_CLIENTS` | `100` | Límite máximo de oyentes concurrentes en Icecast |
| `ICECAST_MAX_SOURCES` | `2` | Límite máximo de fuentes de transmisión (mounts) |
| `ICECAST_ADMIN_USERNAME`| `admin` | Usuario administrador del panel web de Icecast |
| `TTS_VOICE` | `es_ES-carlfm-x_low` | Modelo de voz activo para Piper TTS |

### 2. Construir las imágenes Docker

```bash
# Backend
docker build -t cloud-radio-alom-backend:v1.0.0 ./backend

# Frontend
docker build -t cloud-radio-alom-frontend:v1.0.0 -f frontend/Dockerfile ./frontend

# builds para ambos
docker build --no-cache --pull -t cloud-radio-alom-backend:v1.0.0 ./backend && docker build --no-cache --pull -t cloud-radio-alom-frontend:v1.0.0 -f frontend/Dockerfile ./frontend

docker build -t cloud-radio-alom-backend:v1.0.0 ./backend && docker build -t cloud-radio-alom-frontend:v1.0.0 -f frontend/Dockerfile ./frontend

docker system prune -a --volumes
```

### 3. Crear directorios requeridos y permisos

Antes de levantar los contenedores con Docker Compose, asegúrate de crear los directorios montados como volúmenes persistentes y asignarles los permisos adecuados:

```bash
mkdir -p audio archive tts_models redis_data pgdata
chmod 777 -R audio archive tts_models redis_data pgdata
```

**Propósito de cada directorio:**
- `audio/`: Biblioteca principal de archivos de música (MP3, WAV, FLAC, OGG).
- `archive/`: Grabaciones automáticas de emisiones de audio y podcasts generados.
- `tts_models/`: Modelos de voz ONNX de Piper TTS (`.onnx` y `.onnx.json`).
- `redis_data/`: Persistencia de colas y estado en Redis (`appendonly.aof`).
- `pgdata/`: Persistencia de la base de datos PostgreSQL.

> [!NOTE]
> Si dispones de una biblioteca de música en un disco o ruta externa (como `/media/BACKUP/...`), ajusta la ruta del volumen `/musica:ro` en `docker-compose.yml` según tu entorno, o coméntala si sólo usarás la carpeta local `./audio`.

Para añadir archivos de música a la biblioteca:

```bash
cp /ruta/a/tus/archivos/*.mp3 audio/
```

### 4. Iniciar el sistema

```bash
docker compose up
```

- **Frontend:** http://localhost:3000
- **Backend API:** http://localhost:8000
- **Documentación API:** http://localhost:8000/docs
- **Icecast Live Broadcast:** http://localhost:8080/live

### 5. Usuario por defecto

Cuando se inicia por primera vez, se crea automáticamente un usuario administrador:

| Campo | Valor |
|---|---|
| **Username** | `admin` |
| **Password** | `admin` |
| **PIN** | `1234` |

---

## API REST

### Reproducción

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/status` | GET | Estado actual del reproductor |
| `/api/play` | POST | Iniciar reproducción |
| `/api/pause` | POST | Pausar reproducción |
| `/api/stop` | POST | Detener reproducción |
| `/api/next` | POST | Siguiente pista |
| `/api/prev` | POST | Pista anterior |
| `/api/set_volume` | POST | Ajustar volumen |
| `/api/volume` | GET | Obtener volumen actual |
| `/api/seek` | POST | Buscar posición en la pista actual |

### Cola de Reproducción

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/add_to_queue` | POST | Añadir pista a la cola |
| `/api/queue` | GET | Obtener cola de reproducción |
| `/api/queue/{index}` | DELETE | Eliminar pista de la cola por índice |
| `/api/queue/reorder` | POST | Reordenar cola (drag & drop) |
| `/api/queue/clear` | POST | Limpiar toda la cola |
| `/api/queue/{index}/voice_track` | POST | Asignar un voice track a un ítem de la cola |
| `/api/queue/{index}/voice_track` | DELETE | Eliminar asignación de voice track de un ítem |

### Archivos y Librería

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/files` | GET | Listar archivos de audio disponibles |
| `/api/upload` | POST | Subir un archivo de audio |
| `/api/library/scan` | POST | Escanear directorio de audio y actualizar librería |
| `/api/library/scan/status` | GET | Obtener estado del escaneo actual |
| `/api/library/scan/paths` | POST | Guardar rutas de escaneo |
| `/api/library/scan-lufs` | POST | Escanear y calcular LUFS de todos los tracks |
| `/api/library/scan-lufs/status` | GET | Obtener estado del escaneo LUFS |
| `/api/library/tracks` | GET | Obtener tracks de la librería (con paginación, búsqueda, filtros) |
| `/api/library/tracks/{id}` | GET | Obtener detalle de un track |
| `/api/library/tracks/{id}` | PUT | Actualizar metadatos de un track |
| `/api/library/tracks/{id}` | DELETE | Eliminar un track de la librería |
| `/api/library/tracks/{id}/waveform` | POST | Generar waveform para un track específico |
| `/api/library/statistics` | GET | Estadísticas de la librería |
| `/api/library/file-types` | GET | Obtener tipos de archivo configurados |
| `/api/library/file-types` | POST | Crear un nuevo tipo de archivo |
| `/api/library/file-types/{id}` | PUT | Actualizar un tipo de archivo |
| `/api/library/file-types/{id}` | DELETE | Eliminar un tipo de archivo |

### Cart Wall (Jingles)

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/cart/play` | POST | Reproducir cart (jingle) rapidamente |
| `/api/cart/stop_all` | POST | Detener todos los carts |
| `/api/cartwall/stop` | POST | Detener todos los carts (desde panel Cart Wall) |
| `/api/cartwall/play/{cell_id}` | POST | Reproducir un slot específico del Cart Wall |
| `/api/cartwall/configs` | GET | Obtener configuración del Cart Wall |
| `/api/cartwall/configs` | POST | Crear una nueva configuración de Cart Wall |
| `/api/cartwall/configs/{config_id}` | GET | Obtener una configuración específica |
| `/api/cartwall/configs/{config_id}` | PUT | Actualizar una configuración de Cart Wall |
| `/api/cartwall/configs/{config_id}` | DELETE | Eliminar una configuración de Cart Wall |

### Scheduler

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/scheduler` | GET | Obtener eventos del scheduler |
| `/api/scheduler` | POST | Crear evento en el scheduler (tiempo o DTMF) |
| `/api/scheduler/{event_id}` | PUT | Actualizar un evento |
| `/api/scheduler/{event_id}` | DELETE | Eliminar un evento |
| `/api/scheduler/{event_id}/play-now` | POST | Ejecutar un evento inmediatamente |

> **Eventos DTMF:** Los eventos de tipo `dtmf` se registran automáticamente en el `DTMFManager` vía Redis Pub/Sub. Cuando el detector encuentra la secuencia esperada en el audio entrante, el Scheduler recibe la notificación y ejecuta el evento asociado (reproducir archivo local, cambiar a stream remoto, etc.).

### Playlists

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/playlists` | GET | Obtener todas las playlists guardadas |
| `/api/playlists` | POST | Crear una nueva playlist |
| `/api/playlists/{playlist_id}` | GET | Obtener detalle de una playlist |
| `/api/playlists/{playlist_id}` | PUT | Actualizar una playlist |
| `/api/playlists/{playlist_id}` | DELETE | Eliminar una playlist |
| `/api/playlists/{playlist_id}/tracks` | GET | Obtener tracks de una playlist |
| `/api/playlists/{playlist_id}/tracks` | POST | Añadir tracks a una playlist |
| `/api/playlists/{playlist_id}/tracks/{track_id}` | DELETE | Eliminar un track de una playlist |
| `/api/playlists/{playlist_id}/reorder` | POST | Reordenar tracks dentro de una playlist |
| `/api/playlists/{playlist_id}/load-to-queue` | POST | Cargar playlist a la cola |
| `/api/playlists/{playlist_id}/append-queue` | POST | Guardar playlist existente con la cola actual al final |
| `/api/playlists/{playlist_id}/replace-with-queue` | POST | Reemplazar playlist existente con la cola actual |
| `/api/playlists/save-queue` | POST | Guardar cola actual como nueva playlist |

### Auto-DJ y Teasers

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/auto-dj/status` | GET | Obtener estado y configuración de Auto-DJ |
| `/api/auto-dj/toggle` | POST | Activar/desactivar Auto-DJ |
| `/api/auto-dj/settings` | PUT | Actualizar configuración de Auto-DJ |
| `/api/auto-dj/generate-teaser` | POST | Generar un nuevo avance (teaser) |
| `/api/auto-dj/teasers` | GET | Listar todos los avances generados (historial) |
| `/api/auto-dj/teasers/{teaser_id}/audio` | GET | Reproducir o descargar el audio de un teaser específico |
| `/api/auto-dj/teasers/{teaser_id}` | DELETE | Eliminar un teaser (de BD, disco y cola) |

### Settings

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/settings/{key}` | GET | Obtener una configuración específica |
| `/api/settings/{key}` | PUT | Actualizar una configuración |
| `/api/settings/ui` | GET | Obtener configuraciones de UI (colapsado de paneles) |
| `/api/settings/ui` | PUT | Actualizar configuraciones de UI |
| `/api/settings/crossfade` | GET | Obtener configuración de crossfade |
| `/api/settings/crossfade` | PUT | Actualizar configuración de crossfade |
| `/api/settings/mic` | GET | Obtener configuración de micrófono |
| `/api/settings/mic` | PUT | Actualizar configuración de micrófono |
| `/api/settings/silence-detector` | GET | Obtener configuración del detector de silencio |
| `/api/settings/silence-detector` | PUT | Actualizar configuración del detector de silencio |
| `/api/settings/icecast` | GET | Obtener configuración de transmisión Icecast |
| `/api/settings/icecast` | PUT | Actualizar configuración de transmisión Icecast |
| `/api/settings/normalization` | GET | Obtener configuración de normalización |
| `/api/settings/normalization` | PUT | Actualizar configuración de normalización |
| `/api/settings/volume` | GET | Obtener configuración de volumen persistente |
| `/api/settings/volume` | PUT | Actualizar configuración de volumen persistente |
| `/api/settings/relay` | GET | Obtener configuración de Network Relay |
| `/api/settings/relay` | PUT | Actualizar configuración de Network Relay |
| `/api/settings/archive-enabled` | GET | Obtener estado de grabación automática |
| `/api/settings/archive-enabled` | PUT | Actualizar estado de grabación automática |
| `/api/settings/archive-retention` | GET | Obtener tiempo de retención de grabaciones |
| `/api/settings/archive-retention` | PUT | Actualizar tiempo de retención de grabaciones |
| `/api/settings/archive-format` | GET | Obtener formato de grabaciones (mp3/aac) |
| `/api/settings/archive-format` | PUT | Actualizar formato de grabaciones |
| `/api/settings/archive-bitrate` | GET | Obtener calidad (bitrate) de grabaciones |
| `/api/settings/archive-bitrate` | PUT | Actualizar calidad (bitrate) de grabaciones |
| `/api/settings/file-types/{file_type_id}` | GET | Obtener un tipo de archivo específico |
| `/api/settings/file-types/{file_type_id}` | PUT | Actualizar un tipo de archivo (ganancia, fade, color) |

### DSP / FX

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/dsp` | GET | Obtener configuración DSP desde la BD |
| `/api/dsp` | PUT | Actualizar configuración DSP en BD y en memoria |
| `/api/settings/fx` | GET | Obtener configuración de la cadena DSP completa |
| `/api/settings/fx` | PUT | Actualizar configuración de la cadena DSP |
| `/api/settings/fx/effect/{index}` | PUT | Actualizar un efecto específico de la cadena |
| `/api/settings/fx/effect/{index}/move` | POST | Mover un efecto a otra posición en la cadena |
| `/api/settings/fx/effect/{index}/reset` | POST | Restablecer un efecto a sus valores por defecto |
| `/api/settings/fx/reset` | POST | Restablecer toda la cadena DSP a valores por defecto |

### Autenticación

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/auth/status` | GET | Obtener estado de autenticación (si es requerida, usuario actual) |
| `/api/auth/login` | POST | Iniciar sesión (devuelve access + refresh tokens) |
| `/api/auth/refresh` | POST | Refrescar access token |
| `/api/auth/me` | GET | Obtener usuario actual |
| `/api/auth/lock` | POST | Bloquear la interfaz |
| `/api/auth/unlock` | POST | Desbloquear la interfaz (password o PIN) |
| `/api/auth/change-password` | POST | Cambiar la contraseña del usuario actual |

### Usuarios (solo admin)

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/users` | GET | Listar todos los usuarios |
| `/api/users` | POST | Crear un nuevo usuario |
| `/api/users/{user_id}` | GET | Obtener detalle de un usuario |
| `/api/users/{user_id}` | PUT | Actualizar un usuario |
| `/api/users/{user_id}` | DELETE | Eliminar un usuario |

### Stream Recordings

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/archive/files` | GET | Listar grabaciones del stream |
| `/api/archive/download/{filename}` | GET | Descargar una grabación |
| `/api/archive/toggle` | POST | Iniciar/detener grabación |

### Voice Tracking

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/voicetrack/` | GET | Listar voice tracks disponibles |
| `/api/voicetrack/upload` | POST | Subir un nuevo voice track |
| `/api/voicetrack/{id}` | DELETE | Eliminar un voice track |
| `/api/voicetrack/{id}/audio` | GET | Descargar o reproducir el audio del voice track |
| `/api/voicetrack/{id}` | PUT | Actualizar información del voice track |
| `/api/waveform` | GET | Generar o recuperar datos de forma de onda (waveform) |

### TTS (Time & Temperature Announcer)

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/tts/config` | GET | Obtener configuración del anunciador de hora y clima |
| `/api/tts/config` | PUT | Actualizar configuración del anunciador |
| `/api/tts/trigger` | POST | Disparar anuncio manualmente (prueba) |
| `/api/tts/voices` | GET | Listar voces TTS instaladas y disponibles |
| `/api/tts/voices/install` | POST | Instalar una voz TTS (query param: `voice`) |
| `/api/tts/voices/{voice}` | DELETE | Eliminar una voz TTS instalada |

### Reports & Audit

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/reports/generate` | GET | Generar reporte del sistema |
| `/api/reports/stats` | GET | Obtener estadísticas y auditoría |
| `/api/reports/royalty` | GET | Listar logs de reproducción para regalías (Royalty Logging) |
| `/api/reports/royalty/export` | GET | Exportar reporte de regalías en CSV/XML/JSON |


### RSS & Podcasts

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/rss` | GET | Listar todos los feeds RSS |
| `/api/rss` | POST | Crear un nuevo feed RSS |
| `/api/rss/{id}` | PUT | Actualizar un feed RSS |
| `/api/rss/{id}` | DELETE | Eliminar un feed RSS |
| `/api/rss/{id}/check-now` | POST | Forzar descarga de un feed inmediatamente |

### Salud

| Endpoint | Método | Descripción |
|---|---|---|
| `/api/health` | GET | Health check del sistema |
| `/` | GET | Información de la API |

---

## WebSockets

### 1. `/ws/status` — Estado en Tiempo Real

Conectar a `ws://localhost:8000/ws/status` para recibir actualizaciones en tiempo real (10Hz).

**Query params opcionales:**
- `token` — JWT token para autenticación (si `AUTH_REQUIRED=true`)

**Mensaje de estado (server → client):**

```json
{
  "track_name": "Mi Canción",
  "artist": "Mi Artista",
  "title": "Mi Canción",
  "duration": 245.6,
  "position": 30.2,
  "volume": 0.85,
  "is_playing": true,
  "is_paused": false,
  "state": "playing",
  "vu_level": -12.5,
  "queue_position": 0,
  "queue_length": 5,
  "current_index": 0,
  "next_track": "Siguiente Canción",
  "mic_active": false,
  "queue": [
    {
      "id": "uuid",
      "filename": "/audio/cancion.mp3",
      "artist": "Artista",
      "title": "Canción",
      "duration": 245.6,
      "is_scheduled": false
    }
  ],
  "timestamp": 1719200000
}
```

**Mensajes de control (client → server):**

```json
{"action": "play"}
{"action": "pause"}
{"action": "stop", "fade_out_ms": 2000}
{"action": "next", "fade_out_ms": 2000}
{"action": "prev"}
{"action": "seek", "position": 30.0}
{"action": "set_volume", "volume": 0.85}
{"action": "add_to_queue", "filename": "/audio/cancion.mp3"}
{"action": "remove_from_queue", "index": 2}
{"action": "reorder_queue", "from_index": 3, "to_index": 1}
{"action": "jump_to_queue", "index": 2}
{"action": "cart_play", "filename": "/audio/jingle.mp3"}
{"action": "cart_play", "filename": "stopall"}
{"action": "cart_stop"}
{"action": "mic_on"}
{"action": "mic_off"}
{"action": "ping"}
```

### 2. `/ws/audio` — Streaming de Audio PCM

Conectar a `ws://localhost:8000/ws/audio` para recibir audio PCM sin comprimir.

- **Formato:** S16LE (signed 16-bit little-endian)
- **Canales:** 2 (estéreo)
- **Sample rate:** 44100 Hz
- **Tamaño de chunk:** ~4096 bytes

El primer mensaje es un JSON con el formato:

```json
{
  "type": "audio_format",
  "format": "S16LE",
  "channels": 2,
  "sample_rate": 44100,
  "sample_size": 16
}
```

Luego se reciben mensajes binarios con los datos PCM.

### 3. `/ws/mic` — Micrófono desde el Browser

Conectar a `ws://localhost:8000/ws/mic` para enviar audio del micrófono del browser al servidor.

- **Formato:** S16LE (signed 16-bit little-endian)
- **Canales:** 1 (mono)
- **Sample rate:** 44100 Hz

El browser envía chunks binarios de PCM, y el servidor los mezcla con el audio principal aplicando ducking automático.

---

## Funcionalidades

### ✅ Implementado (MVP)
- **Reproducción continua** con PyAV y NumPy (crossfading programable)
- **Arquitectura Desacoplada** con Redis (Pub/Sub para eventos y listas para colas)
- **WebSocket en tiempo real** a 10Hz con estado completo
- **3 WebSockets:** estado (JSON), audio (PCM binario), micrófono (PCM desde browser)
- **API REST** completa para control de reproducción, librería, playlists, scheduler, settings, FX, auth, usuarios
- **Cart Wall** (Panel de Jingles) con 10 botones configurables y asignación de archivos
- **Playlist Queue** apoyada en Redis con drag & drop para reordenar
- **Scheduler** completo con eventos one-time y recurrentes (días de semana), ejecución inmediata
- **Vúmetro visual** con barras de 16 segmentos y animaciones (Framer Motion)
- **Control de volumen** con slider interactivo
- **Indicador de conexión** con reconexión automática
- **Interfaz oscura** (dark mode) estilo estudio de radio
- **Docker Compose** Cloud-native, sin necesidad de hardware de audio local (audio fluye vía WebSockets/Icecast)
- **Librería de música** con escaneo, metadatos (Mutagen), búsqueda, paginación, filtros
- **Playlists guardadas** en base de datos (crear, guardar, cargar, append, reemplazar, favoritos)
- **Panel de efectos DSP:** ecualizador paramétrico, compresor, limitador, normalización (EBU R128)
- **Detector de silencio** configurable (acción al detectar silencio: play next, repeat, aux playlist)
- **Micrófono desde el browser** con ducking automático y push-to-talk
- **Crossfade configurable** (fade in/out, mix point, trigger por dB)
- **Tipos de archivo** configurables (Music, Commercial, Jingle, Station ID, Voice Track, Bed) con ganancia y fade por tipo
- **Autenticación JWT** con login, refresh, lock/unlock por PIN o password
- **Sistema de permisos** por usuario (11 permisos granulares)
- **Panel de Administración** con gestión de usuarios (crear, editar, eliminar, resetear contraseñas, asignar permisos) y toggle de autenticación obligatoria
- **Usuario admin por defecto** creado automáticamente en el primer inicio
- **Waveform display** configurable
- **Persistencia de cola** en base de datos
- **Auto-DJ Inteligente (Playlist Generator Pro)** con Rotación por Reloj de Formato y lógica Anti-Repetición.
- **Stream Recordings** (grabación y archivo de stream)
- **Reports & Audit** (generación de reportes y estadísticas)
- **Voice Tracking** (grabación, inserción y mezcla de locuciones entre pistas)
- **Teasers Automáticos** (Generación de avances "Lo que viene..." extrayendo hooks de las próximas pistas)
- **Broadcast a Shoutcast/Icecast** (Codificación interna vía PyAV en AAC/MP3, metadatos y reconexión automática)
- **Time & Temperature Announcer (TTS)** (Generación y anuncio automático de la hora y clima con voces neuronales)
- **Generador de Reportes de Derechos de Autor (Royalty Logging):** Módulo de auditoría avanzada que exporta el historial de reproducción de PostgreSQL a formatos legales estandarizados (CSV/XML) exigidos por entidades como BMI, ASCAP, SGAE o SoundExchange.
- **Disparadores por Tonos DTMF:** Análisis DSP en tiempo real para detectar frecuencias DTMF específicas en el audio entrante, permitiendo disparar bloques de comerciales locales de forma automática.
- **Descarga Automática de Podcasts y Noticias (RSS Fetcher):** Worker asíncrono para monitorear feeds RSS, descargar episodios e inyectarlos dinámicamente en el Scheduler.
- **Retransmisión de Señales Externas (Network Relay):** Módulo en el `RadioEngine` capaz de decodificar streams externos en vivo (Shoutcast/Icecast) a través de un worker independiente con `PyAV`. Incluye:
  - **Arquitectura Resiliente:** Sistema de fallback automático al Auto-DJ local en menos de 0.5s si la red cae, con auto-recuperación cuando la señal externa se estabiliza.
  - **API y UI Dedicada:** Integración total vía REST (`GET/PUT /api/settings/relay`) y un panel en Next.js (Tailwind CSS) para control en tiempo real con inyección en caliente sin reiniciar el motor.
  - **Modos Soportados:** `GLOBAL_RELAY` (Forzado 24/7) y `EVENT_RELAY` (Programado/DTMF).

### 🚧 Próximas funcionalidades (Enterprise & Broadcast-Grade)

---

## Estructura del Proyecto

```
theradioCC/
├── .env                          # Variables de entorno
├── docker-compose.yml            # Orquestación Docker
├── README.md
├── audio/                        # Archivos de audio (montados en backend)
├── pgdata/                       # Datos persistentes de PostgreSQL
├── redis_data/                   # Datos persistentes de Redis
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── run.py                    # Entry point para desarrollo local
│   ├── scan_all.py               # Script de escaneo de librería
│   ├── test_waveform.py          # Test de waveform
│   ├── app/
│   │   ├── __init__.py
│   │   ├── main.py               # FastAPI entry point + lifespan
│   │   ├── config.py             # Configuración (pydantic-settings)
│   │   ├── database.py           # SQLAlchemy async engine + session + seed
│   │   ├── redis_client.py       # Async Redis connection pool
│   │   │
│   │   ├── auth/                 # Autenticación JWT
│   │   │   ├── __init__.py
│   │   │   ├── deps.py           # Dependencias FastAPI (get_current_user, etc.)
│   │   │   ├── jwt.py            # Crear/verificar tokens JWT
│   │   │   └── password.py       # Hashing de contraseñas (passlib/bcrypt)
│   │   │
│   │   ├── engine/
│   │   │   ├── radio_engine.py       # PyAV RadioEngine con Redis Sync
│   │   │   ├── dtmf_detector.py      # Algoritmo Goertzel para detección DTMF
│   │   │   ├── dtmf_manager.py       # Orquestador DTMF (Redis Pub/Sub + AudioLineInput)
│   │   │   └── audio_line_input.py   # Conexión PyAV a stream remoto + relay buffer
│   │   │
│   │   ├── models/
│   │   │   ├── models.py         # SQLAlchemy ORM models (incluye RssFeed)
│   │   │   └── schemas.py        # Pydantic models
│   │   │
│   │   ├── services/
│   │   │   ├── redis_queue.py        # Gestión atómica de cola Redis
│   │   │   ├── queue_persistence.py  # Persistencia de cola en DB
│   │   │   ├── teaser_generator.py   # Generador de teasers automáticos
│   │   │   └── rss_fetcher.py        # Worker asíncrono de descarga de podcasts/noticias
│   │   │
│   │   ├── api/
│   │   │   ├── routes.py         # REST API endpoints (reproducción)
│   │   │   ├── websocket.py      # WebSocket handlers (status, audio, mic)
│   │   │   ├── library.py        # Endpoints de librería
│   │   │   ├── settings.py       # Endpoints de configuración
│   │   │   ├── cartwall.py       # Endpoints de Cart Wall
│   │   │   ├── auto_dj.py        # Endpoints de Auto-DJ y Teasers
│   │   │   ├── playlists.py      # Endpoints de playlists
│   │   │   ├── fx.py             # Endpoints de DSP/FX
│   │   │   ├── auth.py           # Endpoints de autenticación
│   │   │   ├── users.py          # Endpoints de usuarios
│   │   │   ├── archive.py        # Endpoints de grabación
│   │   │   ├── reports.py        # Endpoints de reportes
│   │   │   └── rss.py            # Endpoints de gestión de feeds RSS
│   │   │
│   │   ├── scheduler/
│   │   │   └── scheduler.py      # Scheduler de eventos (tiempo + DTMF)
│   │   │
│   │   └── tests/
│   │
│   └── tests/
│
└── frontend/
    ├── Dockerfile
    ├── entrypoint.sh
    ├── package.json
    ├── next.config.js
    ├── tailwind.config.ts
    ├── tsconfig.json
    ├── postcss.config.js
    ├── public/
    └── src/
        ├── app/
        │   ├── layout.tsx        # Root layout (AuthProvider + SettingsProvider)
        │   ├── page.tsx          # Página principal
        │   └── globals.css       # Estilos globales + Tailwind
        │
        ├── components/
        │   ├── AdminPanel.tsx    # Panel de administración de usuarios
        │   ├── CartWall.tsx
        │   ├── ConnectionIndicator.tsx
        │   ├── LockScreen.tsx    # Pantalla de bloqueo (PIN/password)
        │   ├── LoginScreen.tsx   # Pantalla de login
        │   ├── MicrophoneButton.tsx
        │   ├── MusicLibraryPanel.tsx
        │   ├── NowPlaying.tsx
        │   ├── PlaylistQueue.tsx
        │   ├── SavedPlaylistsPanel.tsx
        │   ├── SchedulerPanel.tsx
        │   ├── TransportControls.tsx
        │   ├── VolumeControl.tsx
        │   │
        │   ├── layout/           # Componentes de layout
        │   │   └── ResizablePanel.tsx
        │   │
        │   ├── settings/         # Paneles de configuración
        │   │   ├── CrossfadePanel.tsx
        │   │   ├── FxPanel.tsx
        │   │   ├── LibrarySettingsPanel.tsx
        │   │   ├── MicrophonePanel.tsx
        │   │   ├── SilenceDetectorPanel.tsx
        │   │   └── WaveformSettingsPanel.tsx
        │   │
        │   └── ui/               # Componentes UI reutilizables
        │       ├── Drawer.tsx
        │       └── Popover.tsx
        │
        ├── hooks/                # Custom hooks
        │
        └── lib/                  # Utilidades y contextos
            ├── types.ts          # Tipos TypeScript compartidos
            ├── AuthContext.tsx    # Contexto de autenticación (login, logout, lock, unlock)
            ├── RequirePermission.tsx  # Componente/hook para permisos
            ├── SettingsContext.tsx
            ├── useAudioStream.tsx
            ├── usePlaylists.tsx
            └── useRadioWebSocket.ts
```

---

## Desarrollo Local

### Backend

```bash
cd backend
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m app.main
```

### Frontend

```bash
cd frontend
npm install
npm run dev
```

### ⚠️ Troubleshooting: Redis WARNING Memory overcommit

Si al ejecutar `docker compose up` observas el siguiente warning en los logs de Redis:
`WARNING Memory overcommit must be enabled! Without it, a background save or replication may fail...`

Redis necesita poder usar asignación de memoria sin restricciones estrictas del kernel para hacer respaldos en segundo plano (`BGSAVE`) de manera eficiente.
Para corregirlo en tu máquina Linux anfitriona (fuera del contenedor de Docker):

1. **Corrección temporal** (hasta el próximo reinicio):
   ```bash
   sudo sysctl vm.overcommit_memory=1
   ```

2. **Corrección permanente** (sobrevive reinicios):
   ```bash
   echo 'vm.overcommit_memory = 1' | sudo tee -a /etc/sysctl.conf
   sudo sysctl -p
   ```

### ⚠️ Troubleshooting: Audio apagado, metálico o con ruido (FX - DSP Effects)

Si el audio se escucha **apagado** (como si estuviera al fondo), **metálico** (distorsión tipo robot) o con **ruido de fritura constante**, es probable que el Compresor o AutoAmp estén mal configurados en el panel FX. Aquí está la explicación técnica de por qué ocurre y cómo solucionarlo.

---

#### 🛠️ 1. El Compresor (Sonido metálico / distorsión)

**🔴 ¿Por qué pasa? (El problema)**

El audio digital está compuesto por ondas que suben a valores positivos y bajan a valores negativos cruzando por el cero (0) miles de veces por segundo. El código original estaba leyendo el valor instantáneo de cada muestra individual (`abs(x[i])`) para decidir si bajarle el volumen o no.

Cuando la onda de audio pasaba por cero, el compresor decía "¡El volumen está bajo, no comprimas!" y cuando llegaba al pico decía "¡El volumen está alto, comprime!". Esto hacía que el volumen saltara de arriba a abajo bruscamente miles de veces por segundo, lo cual destruye la forma de la onda y genera distorsión armónica (ese sonido de robot o "metálico"). Además, procesaba el canal Izquierdo (L) y Derecho (R) por separado, lo que arruinaba la imagen estéreo.

**🟢 ¿Cómo se corrigió?**

Se cambió la lógica para que el compresor actúe sobre la **envolvente real** (el pico máximo de cada frame estéreo) en lugar de muestras individuales aisladas:

- **Unificación de canales (Linked Stereo):** En lugar de iterar muestra por muestra, ahora recorre la matriz en bloques de canales (L y R juntos).
- **Cálculo de Pico (Peak Tracking):**
  ```python
  # Busca el pico máximo entre L y R en ese instante
  frame_peak = max(abs(L), abs(R))
  level_db = 20.0 * math.log10(frame_peak / 32768.0)
  ```
- **Aplicación estéreo idéntica:** Una vez que calcula la ganancia necesaria (usando el Ataque y Release corregidos por frame), aplica el mismo nivel de reducción a ambos canales. Esto mantiene el estéreo perfectamente centrado.

**Valores recomendados para el Compresor:**
| Parámetro | Valor | Descripción |
|---|---|---|
| `Threshold` | `-16 dB` | Nivel a partir del cual comprime |
| `Ratio` | `2.0 :1` | Suavidad de compresión |
| `Attack` | `10 ms` | Velocidad de reacción |
| `Release` | `100 ms` | Tiempo de recuperación |
| `Makeup Gain` | `0 dB` | **¡Mantener en 0 dB para evitar clipping!** |
| `Knee` | `6 dB` | Transición suave |

> **⚠️ Importante:** El Compresor arranca **desactivado** por defecto. Actívalo desde el panel FX solo si lo necesitas.

---

#### 🛠️ 2. El AutoAmp (Clics y ruido de fritura - "Zipper Noise")

**🔴 ¿Por qué pasa? (El problema)**

El sistema divide el audio en "chunks" (bloques) de 1024 muestras (aproximadamente 23 milisegundos de audio). El código original calculaba cuánto volumen necesitaba subir o bajar, y le aplicaba una ganancia plana a todo ese bloque.

```python
# CÓDIGO VIEJO (MAL)
gain_linear = 10.0 ** (self._current_gain_db / 20.0)
result = x * gain_linear  # Multiplicaba todo el bloque por el mismo número
```

El problema es que, entre el final del bloque 1 y el principio del bloque 2, había un "escalón" o salto abrupto en la onda de sonido porque la ganancia cambiaba de golpe. A nivel auditivo, estos saltos cada 23 milisegundos se escuchan como un ruido de fritura constante conocido como **"zipper noise"**.

**🟢 ¿Cómo se corrigió?**

Se implementó **Interpolación Lineal**. En lugar de aplicar un solo número de volumen a todo el bloque, calcula una rampa suave:

```python
# CÓDIGO NUEVO (BIEN)
start_gain_linear = 10.0 ** (start_gain_db / 20.0)
end_gain_linear = 10.0 ** (self._current_gain_db / 20.0)
# Crea una rampa suave desde el inicio hasta el final
gain_curve = np.linspace(start_gain_linear, end_gain_linear, len(x), dtype=np.float32)
# Multiplica el audio por esta curva suave
result = x * gain_curve
```

Al multiplicar el audio por una curva gradual, las uniones entre bloques quedan perfectas, eliminando los clics y dejando el audio completamente prístino.

**Valores recomendados para el AutoAmp:**
| Parámetro | Valor | Descripción |
|---|---|---|
| `Target RMS` | `-16 dB` | Nivel objetivo de salida |
| `Attack` | `200 ms` | Velocidad de subida |
| `Release` | `2000 ms` | Velocidad de bajada |
| `Max Gain` | `+9 dB` | Límite máximo de boost |
| `Min Gain` | `-9 dB` | Límite máximo de reducción |

> **⚠️ Importante:** El AutoAmp arranca **desactivado** por defecto. Actívalo desde el panel FX solo si lo necesitas.

---

#### 🛠️ 3. Doble aplicación de volumen (Audio apagado)

**🔴 ¿Por qué pasa? (El problema)**

El volumen se aplicaba **dos veces**: una dentro del `PyAVPlayer.read_chunk()` y otra en el bucle de streaming del `RadioEngine`. Esto causaba que el volumen efectivo fuera `0.85 × 0.85 = 0.7225`, perdiendo ~2.8 dB de nivel.

**🟢 ¿Cómo se corrigió?**

Se eliminó la segunda multiplicación del volumen en el streaming loop:

```python
# ❌ ANTES (se multiplicaba dos veces)
chunk = self._player.read_chunk()  # ya aplicaba volumen 0.85
mixed = self._mixer.mix(chunk)
mixed *= self._volume  # ¡segunda vez! → 0.85 * 0.85 = 0.7225

# ✅ DESPUÉS (se elimina la segunda multiplicación)
chunk = self._player.read_chunk()  # única vez que se aplica volumen
mixed = self._mixer.mix(chunk)
# mixed *= self._volume  ← eliminado
```

---

#### 🔄 Cómo resetear los FX a valores por defecto

Si el audio suena mal después de tocar los FX:

1. Abre el panel **Settings → FX - DSP Effects**
2. Haz clic en **🔄 Reset** (botón rojo/naranja)
3. Confirma en el diálogo **"Yes, Reset"**
4. Los efectos volverán a sus valores por defecto (Compresor y AutoAmp desactivados)

O desde la terminal:

```bash
# Limpiar la configuración DSP de la base de datos
docker exec cloud-radio-alom-db psql -U alom -d cloud_radio_alom -c "DELETE FROM dsp_config;"

# Reiniciar el backend para que cargue los defaults
docker compose restart backend
```

---

### ⚠️ Troubleshooting: Error `layout.js:61 Uncaught SyntaxError: Invalid or unexpected token`

Este error ocurre **solo en modo desarrollo** (`npm run dev`) y es causado por un archivo de caché corrupto de Next.js.

**¿Por qué pasa?**
- Next.js en modo dev usa compilación incremental y guarda el caché en la carpeta `.next/`.
- Si el contenedor se detiene abruptamente mientras Next.js está escribiendo archivos en `.next/`, algunos archivos (como `layout.js`) pueden quedar corruptos.
- Es un problema **exclusivo de desarrollo**; en producción los archivos se compilan una sola vez durante `docker build` y no se modifican en tiempo de ejecución.

**Solución rápida:**
```bash
# Limpiar la caché de Next.js dentro del contenedor
docker exec cloud-radio-alom-frontend sh -c "rm -rf /app/.next"

# Luego recargar la página del navegador (F5)
```

---

## Licencia

**GNU Affero General Public License v3 (AGPL v3)**

Copyright © 2026 Cloud Radio ALOM

Este programa es software libre: puedes redistribuirlo y/o modificarlo bajo los términos de la **GNU Affero General Public License** publicada por la Free Software Foundation, ya sea la versión 3 de la Licencia, o (a tu elección) cualquier versión posterior.

Este programa se distribuye con la esperanza de que sea útil, pero **SIN GARANTÍA ALGUNA**; incluso sin la garantía implícita de **COMERCIABILIDAD** o **IDONEIDAD PARA UN PROPÓSITO PARTICULAR**.

### Lo que esto significa:

- ✅ **Puedes usar** este software para cualquier propósito, incluso comercial.
- ✅ **Puedes modificar** el código y adaptarlo a tus necesidades.
- ✅ **Puedes compartir** copias del software con otros.
- ✅ **Puedes hacer forks** y contribuir mejoras.
- ❗ **Si distribuyes** el software (o lo pones a disposición como servicio web), **debes publicar el código fuente completo** de tus modificaciones bajo la misma licencia AGPL v3.
- ❗ **Cualquier cambio** que hagas y distribuyas debe mantener la misma libertad para los usuarios.

Ver el archivo [LICENSE](LICENSE) para más detalles, o visita https://www.gnu.org/licenses/agpl-3.0.html