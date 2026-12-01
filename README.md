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

Cloud Radio ALOM is a web-based radio automation system for running 24/7 internet or FM/AM stations from Docker.

Instead of requiring a desktop automation app on a studio PC, the server handles audio decoding, mixing, crossfades, scheduling, and Icecast/HLS streaming (PyAV, NumPy, SciPy), while operators control the live queue, cart wall, voice tracks, and library from a Next.js web console. PostgreSQL stores tracks, cue/hook points, saved playlists, schedules, and UI preferences per station, and Redis manages the live playback queue and real-time status updates.

---

## Tech Stack

### Backend (Python)
| Technology | Version | Purpose |
|---|---|---|
| **FastAPI** | 0.111 | Async web framework (REST + WebSockets) |
| **PyAV** | 13.1 | Audio decoding/encoding (FFmpeg bindings) |
| **NumPy** | 1.26 | Audio mixing, crossfading, DSP |
| **SciPy** | 1.11+ | Compiled C IIR/SOS filtering (`lfilter`, `sosfilt` LR4 multiband crossover) |
| **Mutagen** | 1.47 | Metadata reading (ID3, FLAC, OGG, MP4) |
| **SQLAlchemy** | 2.0 | Async ORM with PostgreSQL |
| **asyncpg** | 0.29 | Async PostgreSQL driver |
| **Redis** | 5.0+ | Playback queue, Pub/Sub, cache |
| **python-jose** | 3.3 | JWT (authentication) |
| **passlib** | 1.7 | Password hashing (bcrypt) |
| **Uvicorn** | 0.30 | ASGI server |
| **SoundFile** | 0.12 | WAV file reading/writing |
| **aiortc** | 1.10+ | WebRTC Opus ultra-low-latency microphone over UDP (`<50ms`) |

### Frontend (TypeScript)
| Technology | Version | Purpose |
|---|---|---|
| **Next.js** | 14 (App Router) | React framework with SSR/SSG |
| **React** | 18 | UI components |
| **TypeScript** | 5 | Static typing |
| **Tailwind CSS** | 3 | Utility-first CSS |
| **WebRTC (`RTCPeerConnection`)** | — | Ultra-low-latency Opus microphone capture with automatic `/ws/mic` fallback |
| **Web Audio API** | — | PCM audio streaming via WebSocket + `setSinkId` Main/PFL routing |
| **hls.js** | 1.5+ | Low-latency HLS (`.m3u8`) playback with Icecast fallback in `/embed` |
| **Framer Motion** | 11+ | Animations (VU meter, transitions) |
| **Lucide React** | — | SVG icons |
| **@dnd-kit** | 6 | Drag & drop (queue reordering) |

### Infrastructure
| Technology | Purpose |
|---|---|
| **Docker / Docker Compose** | Containers and orchestration |
| **PostgreSQL 16** | Primary database |
| **Redis 7** | Cache, queues, Pub/Sub |
| **Caddy 2** | Optional HTTPS/WSS reverse proxy (`--profile proxy` local `tls internal`, `--profile proxy-dns` Cloudflare DNS-01) |
| **Coturn** | Optional STUN/TURN relay (`--profile turn`) for WebRTC behind strict NAT |
| **ALSA / PulseAudio** | Host audio (optional) |

---

## Architecture

```
┌──────────────────────────────────────────────────────────────────────────────────────────┐
│                              Frontend (Next.js 14)                                       │
│  ┌──────────┐  ┌──────────────┐  ┌──────────┐  ┌───────────┐  ┌───────────────────────┐ │
│  │Cart Wall │  │ Now Playing  │  │Scheduler │  │  Library  │  │ StationSwitcher / Auth│ │
│  │& AUX 1/2 │  │+ WebRTC Mic  │  │(Events)  │  │+ Duplicates│  │ /embed & /embed/[slug]│ │
│  └──────────┘  └──────────────┘  └──────────┘  └───────────┘  └───────────────────────┘ │
│       │               │               │              │                     │            │
│       └───────────────┼───────────────┴──────────────┘─────────────────────┘            │
│                       │  (X-Station-ID header / ?station_id=1)                           │
│           ┌───────────┴─────── WebRTC, WebSockets & Audio Routing ───────┐              │
│           │  WebRTC Opus (UDP/aiortc) → fallback /ws/mic (PCM S16LE)     │              │
│           │  /ws/status?station_id=   │  /ws/audio?station_id= (Main)    │              │
│           │  HTTP Range PFL (+ setSinkId PFL)                            │              │
│           └──────────────────────────┬───────────────────────────────────┘              │
│                                      │                                                   │
├──────────────────────────────────────┼───────────────────────────────────────────────────┤
│                    Backend (FastAPI)  │                                                   │
│  ┌────────────────────────────────────┴──────────────────────────────────────────────┐  │
│  │  EngineRegistry (Multi-Station: dict[station_id, StationRuntime])                 │  │
│  │  ┌──────────────────────────────────────────────────────────────────────────────┐ │  │
│  │ RadioEngine (PyAV + NumPy) + RadioScheduler + DSPChain + AuxPlayer (per ID)  │ │  │
│  │ • Crossfade / Cue In (DB-hydrated) / Auto Intro / Voice-Overlay-Teaser Guard │ │  │
│  │ • Mic Mixer + Loop Bed / Silence & DTMF Detection                            │ │  │
│  └──────┬──────────────────────┬───────────────────────┬────────────────────────┘ │  │
│  └─────────┼──────────────────────┼───────────────────────┼──────────────────────────┘  │
│            │                      │                       │ (Non-blocking PCM fan-out)     │
│            │                      │                       ▼                                │
│            │                      │       ┌───────────────────────────────────────────────┐│
│            │                      │       │ Broadcast Outputs (Per-Station Workers)       ││
│            │                      │       │ • MultiEncoderManager (N Icecast/Shoutcast)   ││
│            │                      │       │ • HLSStreamer (/tmp/cloud_radio_hls/{id})     ││
│            │                      │       └───────────────────────────────────────────────┘│
│            ▲                      ▲                       ▲                       ▲        │
│            │ Pub/Sub (10Hz)       │ REST API              │ RPUSH/LPOP            │ dtmf   │
│  ┌─────────┴─────────┐  ┌────────┴─────────┐  ┌──────────┴─────────┐  ┌──────────┴──────┐ │
│  │  Redis (Namespaced)│ │  FastAPI Routes  │  │   PostgreSQL DB    │  │  DTMF & Webhooks│ │
│  │  • station:{id}:  │  │  • /api/stations │  │  • StationDB &     │  │  • Goertzel Det.│ │
│  │    queue & status │  │  • /api/webrtc/* │  │    UserStationDB   │  │  • TuneIn / RDS │ │
│  │  • station:{id}:  │  │  • /api/public/  │  │  • station_id FK   │  │  • Anti-SSRF    │ │
│  │    auto_dj_*      │  │    {slug}/*      │  │    across models   │  │    Webhooks     │ │
│  └───────────────────┘  │  • /api/stream/  │  │  • AppSetting(id,  │  └─────────────────┘ │
│                         │    hls/{slug}/*  │  │    station_id,key) │                      │
│                         └──────────────────┘  └────────────────────┘                      │
│                                                                                          │
│  ┌──────────────────────────────────────────────────────────────────────────────────┐  │
│  │  Background Workers (asyncio / ThreadPoolExecutor / Spawn ProcessPool)           │  │
│  │  • RSS Fetcher (Audio Enclosures + Text Headlines → Piper TTS Bulletins)         │  │
│  │  • BPMScanner & LUFSScanner (auto-recovery from BrokenProcessPool poison-pills)  │  │
│  │  • Auto-DJ Pro (Per-Station Format Clocks + Power/Recurrent/Gold + Anti-Repeat)  │  │
│  └──────────────────────────────────────────────────────────────────────────────────┘  │
└──────────────────────────────────────────────────────────────────────────────────────────┘
```

### Audio Pipeline

```
MP3/FLAC/WAV/OGG/WMA & Video Audio Containers
        │
        ▼
  ┌─────────────┐
  │  PyAV       │  Decoding → raw PCM float32
  │  Decoder    │
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  Mutagen    │  Metadata reading (ID3, FLAC, OGG, MP4)
  │  Tags       │
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  NumPy      │  Crossfading (fade in/out, cue_in_ms, mix_out_ms, cue_out_ms)
  │  Crossfade  │  Auto Intro (intro_ms) · Scheduler Overlay · AUX 1/2 · Voice Track
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  DSP FX     │  • Parametric EQ (10-band biquad)
  │  Pipeline   │  • Broadband Compressor & 3-Band LR4 Multiband Broadcast (FM Presets)
  │             │  • Soft Limiter (tanh ceiling) & AutoAmp (EBU R128)
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  Mic Mixer  │  WebRTC Opus (<50ms, aiortc) with automatic /ws/mic PCM fallback
  │  & Loop Bed │  Automatic ducking + looping Bed music with smooth fade-out
  └──────┬──────┘
         │
         ▼
  ┌─────────────┐
  │  Silence    │  Silence detection → play_next, repeat, aux_playlist
  │  Detector   │
  └──────┬──────┘
         │
         ├───► ┌──────────────────────┐
         │     │ MultiEncoderManager  │  N parallel Icecast/Shoutcast streams (MP3/AAC/OGG)
         │     └──────────────────────┘
         ├───► ┌──────────────────────┐
         │     │ HLSStreamer          │  Low-latency .m3u8 + .ts (/api/stream/hls/*) → /embed
         │     └──────────────────────┘
         ▼
  ┌─────────────┐
  │  PCM Stream │  S16LE 44100Hz stereo streaming via WebSocket /ws/audio
  │  WebSocket  │  → Web Audio API + setSinkId Main/PFL routing in browser
  └─────────────┘
```

### Real-Time DTMF Detection (Remote Audio)

```
Remote Stream (Icecast/HTTP live)
        │
        ▼
  ┌──────────────────┐
  │  AudioLineInput  │  Independent worker thread. Connects, demuxes, decodes
  │  (PyAV + Thread) │  and resamples to PCM S16LE 44100Hz stereo.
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
  │  RadioEngine  │                      │  Match?      │
  │  (Mixer)      │                      │  sequence    │
  └──────────────┘                      └──────┬───────┘
                                               │ Yes
                                               ▼
                                      ┌──────────────────┐
                                      │  Redis Pub/Sub   │
                                      │  dtmf:match      │
                                      └──────┬───────────┘
                                             │
                                             ▼
                                      ┌──────────────────┐
                                      │  Scheduler       │
                                      │  (listens Redis) │
                                      │  → runs event    │
                                      └──────────────────┘
```

**AudioLineInput** runs in a separate thread (`threading.Thread`) so it does not block the FastAPI Event Loop or the main RadioEngine audio thread. It exposes a shared buffer (`relay_buffer`) with Float32 PCM chunks so RadioEngine can consume them and pass them through the full DSP pipeline, enabling remote stream retransmission.

### RSS Fetcher — Automatic Podcast & News Downloads

```
RSS Feed (URL configured in DB)
        │
        ▼
  ┌──────────────────┐
  │  HTTPX Async     │  Async GET with strict timeouts
  │  (fetch XML)     │  (connect: 10s, read: 60s)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  XML Parser      │  RSS 2.0 and Atom support
  │  (ElementTree)   │  Extracts guid, title, enclosure url
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  New guid?       │──No──→ Skip (anti-duplication)
  └──────┬───────────┘
         │ Yes
         ▼
  ┌──────────────────┐
  │  Streaming       │  1MB chunked download
  │  Download        │  (prevents RAM saturation)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Clean up        │  Delete previous episode
  │  previous        │  (retention: latest episode only)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Index in        │  Mutagen for metadata
  │  Library         │  → music_tracks (DB)
  └──────┬───────────┘
         │
         ▼
  ┌──────────────────┐
  │  Update          │  If feed is linked to a
  │  Scheduler       │  target_event_id, update filename
  └──────────────────┘
```

### RSS Feed Manager — Parameters & Behavior

The **RSS Feed Manager** does not keep the XML itself (the RSS XML is only the index). It:

1. **Reads the feed XML** (episode list)
2. **Finds an `<enclosure url="...">`** in the most recent episode
3. **Downloads the audio file** pointed to by that `enclosure` (typically an MP3)
4. **Indexes it** into your music library like any other track

---

#### 📝 Form Parameters (shown in the frontend)

| Field | Type | Expected Value | Default |
|---|---|---|---|
| **`name`** | `string` | Descriptive name to identify the feed | *(required)* |
| **`url`** | `string` | **XML** URL of the RSS feed (NOT the audio URL) | *(required)* |
| **`file_type`** | `"Podcast" \| "News"` | How to classify the content in the library | `"Podcast"` |
| **`enabled`** | `boolean` | Whether the worker should check this feed automatically | `true` |
| **`check_interval_minutes`** | `integer` | How often (in minutes) to check for new episodes | `15` |
| **`target_event_id`** | `string \| null` | UUID of a Scheduler event to link | `null` |

---

#### 🔧 Internal Workflow

When you click **⚡ Check Now** (or when the automatic worker runs):

```
1. Takes the feed URL → https://podcasts.files.bbci.co.uk/p02pc9v6.rss

2. Downloads the XML (async HTTP GET with 10s connect + 60s read timeout)

3. Parses the XML (supports RSS 2.0 and Atom)

4. Finds the MOST RECENT episode by date

5. Extracts from that episode:
   ┌─────────────────────────────────────────────────┐
   │ • <guid>        → Unique identifier              │
   │ • <title>       → Episode title                  │
   │ • <enclosure>   → THE KEY!                       │
   │     url="https://.../episode.mp3"                │
   │     type="audio/mpeg"                            │
   └─────────────────────────────────────────────────┘

6. Compares <guid> against the last downloaded one
   → If identical → "No new episodes" (anti-duplication)
   → If new → CONTINUES

7. Downloads the audio via STREAMING (1MB chunks)
   Saves to: /audio/rss/FeedName_Guid_Timestamp.mp3

8. Cleans up the PREVIOUS episode (keeps only the latest)
   → Deletes old .mp3 from disk
   → Deletes old record from music_tracks

9. Indexes the new audio in the library:
   → music_tracks.artist = feed name
   → music_tracks.title = episode title
   → music_tracks.genre = "Podcast" or "News"
   → Reads duration, bitrate, sample rate with Mutagen

10. If linked to a Scheduler event:
    → Updates the event's filename to point to the new .mp3
```

---

#### 🧠 Supported Audio Formats

The system infers the extension based on this table (`rss_fetcher.py`):

| MIME type | Extension | Supported? |
|---|---|---|
| `audio/mpeg` | `.mp3` | ✅ **Most common for podcasts** |
| `audio/wav` | `.wav` | ✅ |
| `audio/ogg` | `.ogg` | ✅ |
| `audio/flac` | `.flac` | ✅ |
| `audio/mp4` / `audio/x-m4a` | `.m4a` | ✅ |
| `audio/aac` | `.aac` | ✅ |
| `audio/opus` | `.opus` | ✅ |

**If type is not detected** → defaults to `.mp3`.

It also detects the extension from the URL itself (e.g., if the URL ends with `.mp3`).

---

#### ❌ What if the feed has NO audio enclosure?

The system responds:
```json
{
  "status": "error",
  "message": "El ítem más reciente no tiene audio (enclosure)",
  "new_episode": false
}
```

This happens if the feed is text-only (such as a regular blog without attached podcast audio).

---

#### 🆚 Key Differences

| You might think... | Reality |
|---|---|
| "RSS Manager downloads the XML" | ❌ The XML is only the **index**. It downloads the **audio** referenced by the XML |
| "Any RSS feed works" | ❌ **Only feeds with** `<enclosure url="...mp3">`. Plain-text feeds will not work |
| "It stores all historical episodes" | ❌ **Only keeps the LATEST**. When a new one arrives, the previous one is removed |
| "Audio just sits in `/audio/rss/`" | ❌ It also **indexes it in the library** (`music_tracks`) and can **link it to the Scheduler** |
| "Worker runs every exact N minutes" | ❌ It checks **every 60 seconds** whether any feed is due based on `check_interval_minutes` |

---

#### 📊 Example with BBC Witness History

The feed `https://podcasts.files.bbci.co.uk/p02pc9v6.rss` is **ideal** because:

- ✅ It has `<enclosure url="https://...mp3">` with real audio
- ✅ It has unique `<guid>` per episode
- ✅ It has `<pubDate>` to sort episodes
- ✅ MP3 duration is ~9 minutes (~5–8 MB)
- ✅ Real BBC podcast with full metadata

**When tested, you will see:**
```
New episode: "The Vietnam War: The fall of Saigon"
↓
Downloading: https://mp3...bbc...mp3 → /audio/rss/BBC_Witness_History_guid.mp3
↓
Indexed: artist="BBC Witness History", title="The Vietnam War...", duration=540s
```

---

### Performance & Session Management

To ensure audio streaming (PCM) is never interrupted by CPU-heavy operations:

- **Async Password Validation:** Bcrypt password hashing is intentionally slow to prevent brute-force attacks. To avoid blocking the FastAPI *Event Loop* (which would stall the audio WebSocket stream), all password validations (`login`, `unlock`) run in a background **Threadpool Executor** (`asyncio.to_thread`).
- **Using Lock Screen:** Operators are recommended to use quick Lock/Unlock via 4-digit PIN for short breaks instead of logging out (`Logout`). Logging out unmounts the React component tree and forces a full UI reload, saturating the browser main thread for a few hundred milliseconds and potentially causing *AudioWorklet* buffer stutter. The Lock Screen acts as a visual overlay that keeps the player active and smooth in the background.
- **Lock Screen Security:** Includes rate-limiting stored in `localStorage`. After 6 incorrect PIN/password attempts, a temporary 30-second lockout activates, escalating to 60 seconds on repeat failures, preventing brute-force attempts even across page refreshes.

### Intelligent Auto-DJ (Playlist Generator Pro)

To guarantee the station never goes silent without human intervention, the backend runs a native background worker inside the FastAPI Lifespan:

- **Atomic Monitoring:** The worker checks **Redis** queue length (`LLEN radio_queue`) every 2 seconds.
- **Threshold Injection:** If the queue drops below a configurable minimum (e.g., 3 tracks), the generator automatically injects new tracks.
- **Format Clock:** Tracks are not picked purely at random; they follow a category rotation pattern (e.g., `A, B, C`) defined by the administrator.
- **Anti-Repetition Logic (Cold Selection):** For the active category, the engine queries PostgreSQL for the 15 tracks that have gone longest without playing (`ORDER BY last_played ASC`), picks one at random, and commits its updated timestamp to guarantee constant rotation.

---

## Quick Start

### 1. Environment Variables

Copy `.env.example` to `.env` and adjust values as needed:

```bash
cp .env.example .env
```

Available variables:

| Variable | Default / Example | Description |
|---|---|---|
| `NODE_ENV` | `development` | Environment mode (`development` for hot-reload or `production`) |
| `TZ` | `America/Guatemala` | Container timezone for scheduling and logs |
| `POSTGRES_USER` | `alom` | PostgreSQL user |
| `POSTGRES_PASSWORD` | `alom_password` | PostgreSQL password |
| `POSTGRES_DB` | `cloud_radio_alom` | PostgreSQL database name |
| `DB_HOST` | `db` | PostgreSQL service host in Docker |
| `DB_PORT` | `5432` | PostgreSQL port |
| `REDIS_HOST` | `redis` | Redis service host in Docker |
| `REDIS_PORT` | `6379` | Redis port |
| `STREAM_HOST` | `0.0.0.0` | Backend API bind host |
| `STREAM_PORT` | `8000` | Backend API and WebSockets port |
| `AUDIO_DIR` | `/audio` | Audio files directory inside the container |
| `NEXT_PUBLIC_API_URL` | `http://localhost:8000` | Public REST API URL for the frontend |
| `NEXT_PUBLIC_WS_URL` | `ws://localhost:8000/ws/status` | Public status WebSocket URL for the frontend |
| `WATCHPACK_POLLING` | `true` | Enables polling for frontend hot-reload in Docker |
| `ICECAST_PORT` | `8080` | Icecast HTTP port |
| `ICECAST_PASSWORD` | `hackme` | Icecast broadcast password (source, relay, and admin) |
| `ICECAST_MAX_CLIENTS` | `100` | Maximum concurrent Icecast listeners |
| `ICECAST_MAX_SOURCES` | `2` | Maximum broadcast sources (mounts) |
| `ICECAST_ADMIN_USERNAME`| `admin` | Icecast web admin username |
| `TTS_VOICE` | `es_ES-carlfm-x_low` | Active Piper TTS voice model |
| `JWT_SECRET` | `change-me-in-production` | Secret key for signing JWT access and refresh tokens |
| `RADIO_DOMAIN` | `radio.local` | Domain name for optional Caddy HTTPS/WSS reverse proxy (`--profile proxy` / `--profile proxy-dns`) |
| `CF_API_TOKEN` | — | Cloudflare API token with DNS:Edit permission for Let's Encrypt DNS-01 (`--profile proxy-dns`) |
| `E2E_BASE_URL` | `http://localhost:3000` | Frontend URL for Playwright E2E tests in Docker |
| `E2E_API_URL` | `http://localhost:8000` | Backend URL for Playwright E2E tests in Docker |

### 2. Build Docker Images

`docker compose up -d --build` builds the `backend` and `frontend` images automatically. You can also build them manually if needed:

```bash
# Backend
docker build -t cloud-radio-alom-backend:v1.0.0 ./backend

# Frontend
docker build -t cloud-radio-alom-frontend:v1.0.0 -f frontend/Dockerfile ./frontend

# Build both without cache
docker build --no-cache --pull -t cloud-radio-alom-backend:v1.0.0 ./backend && docker build --no-cache --pull -t cloud-radio-alom-frontend:v1.0.0 -f frontend/Dockerfile ./frontend
```

### 3. Create Required Directories & Permissions

Before starting containers with Docker Compose, create the persistent volume directories and assign write permissions where required:

```bash
mkdir -p audio archive tts_models redis_data pgdata
chmod 777 -R audio archive tts_models
```

**Directory purposes:**
- `audio/`: Primary music library (MP3, WAV, FLAC, OGG).
- `archive/`: Automatic stream recordings and generated podcasts.
- `tts_models/`: Piper TTS ONNX voice models (`.onnx` and `.onnx.json`).
- `redis_data/`: Redis queue and state persistence (`appendonly.aof`).
- `pgdata/`: PostgreSQL database persistence (managed by the Postgres container; do not apply `chmod 777`).

> [!NOTE]
> If you have an external music library on disk, set `EXTRA_MUSIC_DIR` in `.env` and uncomment the `/musica:ro` volume mount under `backend` in `docker-compose.yml`.

To add music files to the library:

```bash
cp /path/to/your/files/*.mp3 audio/
```

### 4. Start the System

```bash
docker compose up -d --build
```

To enable the optional **Caddy HTTPS/WSS reverse proxy** (required for browser microphone `/ws/mic` and Web MIDI on non-localhost domains; routes `/api/*`, `/ws/*`, `/live*`, and frontend under one HTTPS origin):

- **Local LAN mode (`tls internal`):**
  ```bash
  # Set RADIO_DOMAIN=radio.local in .env, then:
  docker compose --profile proxy up -d

  # Trust Caddy's local root CA on Linux:
  sudo cp ./caddy/caddy_data/caddy/pki/authorities/local/root.crt /usr/local/share/ca-certificates/caddy-radio-local.crt && sudo update-ca-certificates
  ```
- **Real domain / LAN with Cloudflare SSL (`DNS-01`):**
  ```bash
  # Set RADIO_DOMAIN=radio.yourdomain.com and CF_API_TOKEN=... in .env, then:
  docker compose --profile proxy-dns up -d --build
  ```
- **Optional TURN/STUN Relay for WebRTC behind strict NAT (`coturn`):**
  ```bash
  # Configure COTURN_* and WEBRTC_TURN_* in .env, then:
  docker compose --profile turn up -d
  ```

- **Frontend:** http://localhost:3000
- **Backend API:** http://localhost:8000
- **API Docs (Swagger UI):** http://localhost:8000/docs
- **Icecast Live Broadcast:** http://localhost:8080/live

### 5. Default User

On first startup, a default administrator account is created automatically:

| Field | Value |
|---|---|
| **Username** | `admin` |
| **Password** | `admin` |
| **PIN** | `1234` |

---

## REST API

> [!NOTE]
> **Authentication & Multi-Station Resolution:** All business endpoints require an `Authorization: Bearer <access_token>` header (plus module-specific permissions). Public endpoints are limited to `/api/auth/login`, `/api/auth/refresh`, `/api/auth/status`, `/api/status`, `/api/health`, `/api/metrics`, `/api/webrtc/config`, `/api/stations` (read), `/api/public/*`, `/api/stream/hls/*`, `POST /api/requests`, `POST /api/public/{station_slug}/requests` (rate-limited), and `/`.
> Multi-station requests resolve the active station via `?station_id=<id>` → `X-Station-ID: <id>` header → default `1` (`slug="default"`), preserving 100% backward compatibility. You can test the entire API interactively from **Swagger UI** (`http://localhost:8000/docs`) using the **Authorize** button.

### Playback

| Endpoint | Method | Description |
|---|---|---|
| `/api/status` | GET | Health / status endpoint |
| `/api/play` | POST | Start playback |
| `/api/pause` | POST | Pause playback |
| `/api/stop` | POST | Stop playback |
| `/api/next` | POST | Next track |
| `/api/prev` | POST | Previous track |
| `/api/set_volume` | POST | Set volume |
| `/api/volume` | GET | Get current volume |
| `/api/seek` | POST | Seek position in current track |

### Playback Queue

| Endpoint | Method | Description |
|---|---|---|
| `/api/add_to_queue` | POST | Add track to queue |
| `/api/queue` | GET | Get playback queue |
| `/api/queue/batch-add` | POST | Batch add multiple tracks to queue |
| `/api/queue/shuffle` | POST | Shuffle current playback queue |
| `/api/queue/{index}` | DELETE | Remove track from queue by index |
| `/api/queue/reorder` | POST | Reorder queue (drag & drop) |
| `/api/queue/clear` | POST | Clear entire queue |
| `/api/queue/{index}/voice_track` | POST | Assign a voice track to a queue item |
| `/api/queue/{index}/voice_track` | DELETE | Remove voice track assignment from an item |

### Files & Library

| Endpoint | Method | Description |
|---|---|---|
| `/api/files` | GET | List available audio files |
| `/api/upload` | POST | Upload an audio file |
| `/api/library/scan` | POST | Scan audio directory and update library |
| `/api/library/scan/status` | GET | Get current scan status |
| `/api/library/scan/paths` | POST | Save scan paths |
| `/api/library/scan-lufs` | POST | Scan and compute LUFS for all tracks |
| `/api/library/scan-lufs/status` | GET | Get LUFS scan status |
| `/api/library/scan-bpm` | POST | Trigger background BPM detection for unanalyzed tracks |
| `/api/library/scan-bpm/status` | GET | Get background BPM scan progress |
| `/api/library/duplicates` | GET | Detect exact (`file_hash`) and similar (`artist + title`) duplicates |
| `/api/library/tracks` | GET | Get library tracks (pagination, search, filters) |
| `/api/library/tracks/by-path` | GET | Look up a library track by its `filepath` or `filename` |
| `/api/library/tracks/{id}` | GET | Get track details |
| `/api/library/tracks/{id}` | PUT | Update track metadata |
| `/api/library/tracks/{id}` | DELETE | Delete a track from the library |
| `/api/library/tracks/{id}/waveform` | POST | Generate waveform for a specific track |
| `/api/library/statistics` | GET | Library statistics |
| `/api/library/file-types` | GET | Get configured file types |
| `/api/library/file-types` | POST | Create a new file type |
| `/api/library/file-types/{id}` | PUT | Update a file type |
| `/api/library/file-types/{id}` | DELETE | Delete a file type |

### Cart Wall (Jingles)

| Endpoint | Method | Description |
|---|---|---|
| `/api/cart/play` | POST | Play cart (jingle) quickly |
| `/api/cart/stop_all` | POST | Stop all carts |
| `/api/cartwall/stop` | POST | Stop all carts (from Cart Wall panel) |
| `/api/cartwall/play/{cell_id}` | POST | Play a specific Cart Wall slot |
| `/api/cartwall/configs` | GET | Get Cart Wall configurations |
| `/api/cartwall/configs` | POST | Create a new Cart Wall configuration |
| `/api/cartwall/configs/{config_id}` | GET | Get a specific configuration |
| `/api/cartwall/configs/{config_id}` | PUT | Update a Cart Wall configuration |
| `/api/cartwall/configs/{config_id}` | DELETE | Delete a Cart Wall configuration |

### Scheduler

| Endpoint | Method | Description |
|---|---|---|
| `/api/scheduler` | GET | Get scheduler events |
| `/api/scheduler` | POST | Create scheduler event (time or DTMF) |
| `/api/scheduler/{event_id}` | PUT | Update an event |
| `/api/scheduler/{event_id}` | DELETE | Delete an event |
| `/api/scheduler/{event_id}/play-now` | POST | Execute an event immediately |
| `/api/scheduler/reorder` | POST | Reorder scheduler events priority |

> **DTMF Events:** `dtmf`-type events are automatically registered in `DTMFManager` via Redis Pub/Sub. When the detector matches the expected sequence in incoming audio, the Scheduler receives the notification and executes the associated event (play local file, switch to remote stream, etc.).

### Playlists

| Endpoint | Method | Description |
|---|---|---|
| `/api/playlists` | GET | Get all saved playlists |
| `/api/playlists` | POST | Create a new playlist |
| `/api/playlists/smart` | POST | Create a dynamic rule-based Smart Playlist |
| `/api/playlists/{playlist_id}/evaluate` | GET | Evaluate a Smart Playlist and list matching tracks |
| `/api/playlists/{playlist_id}` | GET | Get playlist details |
| `/api/playlists/{playlist_id}` | PUT | Update a playlist |
| `/api/playlists/{playlist_id}` | DELETE | Delete a playlist |
| `/api/playlists/{playlist_id}/tracks` | GET | Get playlist tracks |
| `/api/playlists/{playlist_id}/tracks` | POST | Add tracks to a playlist |
| `/api/playlists/{playlist_id}/tracks/{track_id}` | DELETE | Remove a track from a playlist |
| `/api/playlists/{playlist_id}/reorder` | POST | Reorder tracks within a playlist |
| `/api/playlists/{playlist_id}/load-to-queue` | POST | Load playlist into queue |
| `/api/playlists/{playlist_id}/append-queue` | POST | Append current queue to existing playlist |
| `/api/playlists/{playlist_id}/replace-with-queue` | POST | Replace existing playlist with current queue |
| `/api/playlists/save-queue` | POST | Save current queue as a new playlist |

### Auto-DJ & Teasers

| Endpoint | Method | Description |
|---|---|---|
| `/api/auto-dj/status` | GET | Get Auto-DJ status and settings |
| `/api/auto-dj/toggle` | POST | Enable/disable Auto-DJ |
| `/api/auto-dj/settings` | PUT | Update Auto-DJ settings |
| `/api/auto-dj/generate-teaser` | POST | Generate a new teaser |
| `/api/auto-dj/teasers` | GET | List all generated teasers (history) |
| `/api/auto-dj/teasers/{teaser_id}/audio` | GET | Stream or download teaser audio |
| `/api/auto-dj/teasers/{teaser_id}` | DELETE | Delete a teaser (DB, disk, and queue) |
| `/api/auto-dj/clocks` | GET / POST | List or create hourly Format Clocks |
| `/api/auto-dj/clocks/{clock_id}` | PUT / DELETE | Update or delete a Format Clock |

### Ad Scheduler (Commercials)

| Endpoint | Method | Description |
|---|---|---|
| `/api/ads/campaigns` | GET / POST | List or create commercial campaigns |
| `/api/ads/campaigns/{id}` | PUT / DELETE | Update or delete a commercial campaign |
| `/api/ads/spots` | GET / POST | List or create commercial spots |
| `/api/ads/slots` | GET / POST | List or create Hour × Minute commercial break slots |
| `/api/ads/reports/proof-of-performance` | GET | Export client Proof of Performance (`csv`, `json`, `html`) |

### Library (Cue Points, PFL & Batch)

| Endpoint | Method | Description |
|---|---|---|
| `/api/library/tracks/{track_id}/pfl` | GET | Authenticated local PFL audio streaming (HTTP `Range`) |
| `/api/library/tracks/{track_id}/auto-trim` | POST | Detect `cue_in_ms` / `cue_out_ms` silence boundaries |
| `/api/library/batch-update` | POST | Bulk update category, genre, tags, or disabled flag |
| `/api/library/batch-analyze` | POST | Batch Auto-Trim analysis across multiple tracks |

### Settings

| Endpoint | Method | Description |
|---|---|---|
| `/api/settings/{key}` | GET | Get a specific setting |
| `/api/settings/{key}` | PUT | Update a setting |
| `/api/settings/ui` | GET | Get UI settings (panel collapse state) |
| `/api/settings/ui` | PUT | Update UI settings |
| `/api/settings/crossfade` | GET | Get crossfade settings |
| `/api/settings/crossfade` | PUT | Update crossfade settings |
| `/api/settings/mic` | GET | Get microphone settings |
| `/api/settings/mic` | PUT | Update microphone settings |
| `/api/settings/silence-detector` | GET | Get silence detector settings |
| `/api/settings/silence-detector` | PUT | Update silence detector settings |
| `/api/settings/icecast` | GET | Get Icecast broadcast settings |
| `/api/settings/icecast` | PUT | Update Icecast broadcast settings |
| `/api/settings/normalization` | GET | Get normalization settings |
| `/api/settings/normalization` | PUT | Update normalization settings |
| `/api/settings/volume` | GET | Get persistent volume setting |
| `/api/settings/volume` | PUT | Update persistent volume setting |
| `/api/settings/relay` | GET | Get Network Relay settings |
| `/api/settings/relay` | PUT | Update Network Relay settings |
| `/api/settings/archive-enabled` | GET | Get automatic recording status |
| `/api/settings/archive-enabled` | PUT | Update automatic recording status |
| `/api/settings/archive-retention` | GET | Get recording retention days |
| `/api/settings/archive-retention` | PUT | Update recording retention days |
| `/api/settings/archive-format` | GET | Get recording format (`mp3`/`aac`/`ogg`) |
| `/api/settings/archive-format` | PUT | Update recording format |
| `/api/settings/archive-bitrate` | GET | Get recording bitrate |
| `/api/settings/archive-bitrate` | PUT | Update recording bitrate |
| `/api/settings/file-types/{file_type_id}` | GET | Get a specific file type |
| `/api/settings/file-types/{file_type_id}` | PUT | Update a file type (gain, fade, color) |
| `/api/settings/controllers` | GET / PUT | Get or update Studio Controller (MIDI / keyboard) mappings |
| `/api/settings/auto-intro` | GET / PUT | Get or update Auto Intro sweeper overlay settings |

### DSP / FX

| Endpoint | Method | Description |
|---|---|---|
| `/api/dsp` | GET | Get DSP configuration from DB |
| `/api/dsp` | PUT | Update DSP configuration in DB and memory |
| `/api/settings/fx` | GET | Get full DSP chain configuration |
| `/api/settings/fx` | PUT | Update full DSP chain configuration |
| `/api/settings/fx/effect/{index}` | PUT | Update a specific effect in the chain |
| `/api/settings/fx/effect/{index}/move` | POST | Move an effect to another position |
| `/api/settings/fx/effect/{index}/reset` | POST | Reset an effect to defaults |
| `/api/settings/fx/reset` | POST | Reset the entire DSP chain to defaults |
| `/api/settings/fx/presets` | GET | List FM broadcast multiband presets |
| `/api/settings/fx/preset` | POST | Apply an FM broadcast preset and persist to DB |

### Authentication

| Endpoint | Method | Description |
|---|---|---|
| `/api/auth/status` | GET | Get auth status (`auth_required`, current user) |
| `/api/auth/login` | POST | Log in (returns access + refresh tokens) |
| `/api/auth/refresh` | POST | Refresh access token |
| `/api/auth/me` | GET | Get current user |
| `/api/auth/lock` | POST | Lock the UI |
| `/api/auth/unlock` | POST | Unlock the UI (password or PIN) |
| `/api/auth/change-password` | POST | Change current user's password |

### Users (Admin Only)

| Endpoint | Method | Description |
|---|---|---|
| `/api/users` | GET | List all users |
| `/api/users` | POST | Create a new user |
| `/api/users/{user_id}` | GET | Get user details |
| `/api/users/{user_id}` | PUT | Update a user |
| `/api/users/{user_id}` | DELETE | Delete a user |

### Stream Recordings & Cloud Backup

| Endpoint | Method | Description |
|---|---|---|
| `/api/archive/files` | GET | List stream recordings |
| `/api/archive/download/{filename}` | GET | Download a recording |
| `/api/archive/toggle` | POST | Start/stop recording |
| `/api/archive/cloud-status` | GET | Check S3/MinIO cloud backup configuration status |
| `/api/archive/cloud-sync` | POST | Sync local archive recordings to S3/MinIO |

### Voice Tracking & Segue Editor

The **Visual Segue Editor (3-Track Mix-Minus)** (accessible via right-click on any track in the live **Playlist** queue) provides a synchronized 3-track timeline to fine-tune transitions between:
1. **Outgoing Track** (last ~20s of the previous track)
2. **Voice Track + Ducking Envelope** (optional voice-over and automatic background music attenuation)
3. **Incoming Track** (first ~20s of the next track)

Operators can adjust `offset_ms` (voice-track timing offset), `duck_level` (music attenuation during speech), `fade_in_ms`, and `fade_out_ms`, preview the mix locally, and persist the segue configuration per queue position.

| Endpoint | Method | Description |
|---|---|---|
| `/api/voicetrack/` | GET | List available voice tracks |
| `/api/voicetrack/upload` | POST | Upload a new voice track |
| `/api/voicetrack/{id}` | DELETE | Delete a voice track |
| `/api/voicetrack/{id}/audio` | GET | Download or play voice track audio |
| `/api/voicetrack/{id}` | PUT | Update voice track metadata |
| `/api/voicetrack/segue/{queue_index}` | GET | Get segue/crossfade parameters for a queue position |
| `/api/voicetrack/segue/{queue_index}/waveforms` | GET | Get normalized transition waveform peaks for outgoing, voice track, and incoming tracks |
| `/api/voicetrack/segue` | POST | Save segue/crossfade parameters between adjacent tracks (Redis + live queue) |
| `/api/voicetrack/segue/preview` | POST | Render an authenticated 3-track WAV mix preview using current slider/drag parameters |
| `/api/waveform` | GET | Generate or fetch waveform peak data |

### TTS (Time, Temperature & Bulletins)

| Endpoint | Method | Description |
|---|---|---|
| `/api/tts/config` | GET | Get Time & Temperature announcer settings |
| `/api/tts/config` | PUT | Update announcer settings |
| `/api/tts/trigger` | POST | Trigger announcement manually (test) |
| `/api/tts/bulletin/preview` | POST | Preview a TTS news/weather bulletin |
| `/api/tts/bulletin/trigger` | POST | Trigger a TTS bulletin on air |
| `/api/tts/voices` | GET | List installed and available TTS voices |
| `/api/tts/voices/install` | POST | Install a TTS voice (query param: `voice`) |
| `/api/tts/voices/{voice}` | DELETE | Remove an installed TTS voice |

### Reports, Telemetry & Audit

| Endpoint | Method | Description |
|---|---|---|
| `/api/reports/generate` | GET | Generate system report |
| `/api/reports/stats` | GET | Get statistics and audit data |
| `/api/reports/royalty` | GET | List royalty playback logs |
| `/api/reports/royalty/export` | GET | Export royalty report in CSV/XML/JSON |
| `/api/reports/audience` | GET | Get audience listener telemetry & Icecast stats |

### RSS & Podcasts

| Endpoint | Method | Description |
|---|---|---|
| `/api/rss` | GET | List all RSS feeds |
| `/api/rss` | POST | Create a new RSS feed |
| `/api/rss/{id}` | PUT | Update an RSS feed |
| `/api/rss/{id}` | DELETE | Delete an RSS feed |
| `/api/rss/{id}/check-now` | POST | Force immediate feed check/download |

### External Metadata Webhooks, Broadcast Outputs & Public Widgets

| Endpoint | Method | Description |
|---|---|---|
| `/api/metadata/broadcast-outputs` | GET / PUT | Get or update TuneIn AIR & RDS (TCP/UDP) metadata outputs |
| `/api/metadata/webhooks` | GET / PUT | Get or update webhook config (anti-SSRF validated) |
| `/api/metadata/webhooks/test` | POST | Send a test Now Playing webhook payload |
| `/api/public/now-playing` | GET | Public read-only Now Playing metadata widget endpoint for default station (with `stream_urls`) |
| `/api/public/{station_slug}/now-playing` | GET | Public read-only Now Playing metadata widget endpoint for a specific station slug |
| `/api/public/history` | GET | Public read-only recent playback history endpoint |
| `/api/public/catalog` | GET | Public read-only searchable music catalog for the `/embed` request widget (default station) |
| `/api/public/{station_slug}/catalog` | GET | Public read-only searchable music catalog for a specific station slug |

### Broadcast Pro (Multi-Encoder, HLS, AUX Players, Song Requests & Audit Log)

| Endpoint | Method | Description |
|---|---|---|
| `/api/encoders` | GET / POST | List or create Icecast/Shoutcast broadcast encoders |
| `/api/encoders/{encoder_id}` | PUT / DELETE | Update or delete a broadcast encoder |
| `/api/encoders/{encoder_id}/toggle` | POST | Enable or disable an encoder destination |
| `/api/settings/hls` | GET / PUT | Get or update HLS output settings |
| `/api/stream/hls/index.m3u8` | GET | Public HLS live playlist (default station) |
| `/api/stream/hls/{segment_name}` | GET | Public HLS MPEG-TS segment (default station) |
| `/api/stream/hls/{station_slug}/index.m3u8` | GET | Public HLS live playlist for a specific station slug |
| `/api/stream/hls/{station_slug}/{segment_name}` | GET | Public HLS MPEG-TS segment for a specific station slug |
| `/api/aux/status` | GET | Get status of AUX players |
| `/api/aux/browse` | GET | Single-level folder autocomplete (`/` prefix) or PostgreSQL `MusicTrack` search for AUX 1 & 2 |
| `/api/aux/{slot}/play` | POST | Play an audio file in an AUX player slot |
| `/api/aux/{slot}/stop` | POST | Stop an AUX player slot |
| `/api/aux/{slot}/volume` | PUT | Set AUX player slot volume |
| `/api/requests` | POST / GET | Submit a listener song request (public, rate-limited) or list requests |
| `/api/public/{station_slug}/requests` | POST | Submit a public listener song request for a specific station slug |
| `/api/requests/{req_id}/approve` | POST | Approve a song request and enqueue it |
| `/api/requests/{req_id}/reject` | POST | Reject a song request |
| `/api/audit-logs` | GET | List system audit log entries |
| `/api/audit-logs/export` | GET | Export audit logs as CSV |

### WebRTC Microphone (Ultra-Low Latency)

| Endpoint | Method | Description |
|---|---|---|
| `/api/webrtc/config` | GET | Return WebRTC availability and STUN/TURN ICE servers |
| `/api/webrtc/mic/offer` | POST | Negotiate SDP offer/answer (`aiortc` Opus) and start mic capture (`use_mic` required) |
| `/api/webrtc/mic/{peer_id}` | DELETE | Close an active WebRTC microphone peer session (`use_mic` required) |

### Multi-Station Management (Multi-Tenant)

| Endpoint | Method | Description |
|---|---|---|
| `/api/stations` | GET / POST | List accessible stations (with live runtime state) or create a new station (Admin) |
| `/api/stations/{station_id}` | GET / PUT / DELETE | Get, update, or delete a station (`id=1` default station is protected) |
| `/api/stations/{station_id}/start` | POST | Start a station's `StationRuntime` in `EngineRegistry` (Admin) |
| `/api/stations/{station_id}/stop` | POST | Stop a station's `StationRuntime` cleanly (Admin) |
| `/api/stations/{station_id}/users` | PUT | Assign operator access (`UserStationDB`) for a station (Admin) |

### Observability & Metrics

| Endpoint | Method | Description |
|---|---|---|
| `/api/metrics` | GET | Prometheus text exposition metrics |
| `/api/metrics/json` | GET | Authenticated JSON telemetry summary |

### Health

| Endpoint | Method | Description |
|---|---|---|
| `/api/health` | GET | System health check |
| `/` | GET | API information |

---

## WebSockets

### 1. `/ws/status` — Real-Time Status

Connect to `ws://localhost:8000/ws/status?token=<access_token>&station_id=1` to receive real-time updates (10Hz).

**Query params:**
- `token` (required) — Valid JWT `access_token` (connection is closed with code `4001` if missing or invalid; each control action validates user permissions).
- `station_id` (optional, default `1`) — Target station ID (validated against per-station RBAC).

**Status message (server → client):**

```json
{
  "track_name": "My Song",
  "artist": "My Artist",
  "title": "My Song",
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
  "next_track": "Next Song",
  "mic_active": false,
  "queue": [
    {
      "id": "uuid",
      "filename": "/audio/song.mp3",
      "artist": "Artist",
      "title": "Song",
      "duration": 245.6,
      "is_scheduled": false
    }
  ],
  "timestamp": 1719200000
}
```

**Control messages (client → server):**

```json
{"action": "play"}
{"action": "pause"}
{"action": "stop", "fade_out_ms": 2000}
{"action": "next", "fade_out_ms": 2000}
{"action": "prev"}
{"action": "seek", "position": 30.0}
{"action": "set_volume", "volume": 0.85}
{"action": "add_to_queue", "filename": "/audio/song.mp3"}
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

### 2. `/ws/audio` — PCM Audio Streaming

Connect to `ws://localhost:8000/ws/audio?token=<access_token>&station_id=1` to receive uncompressed PCM audio.

- **Format:** S16LE (signed 16-bit little-endian)
- **Channels:** 2 (stereo)
- **Sample rate:** 44100 Hz
- **Chunk size:** ~4096 bytes

The first message is a JSON descriptor with the audio format:

```json
{
  "type": "audio_format",
  "format": "S16LE",
  "channels": 2,
  "sample_rate": 44100,
  "sample_size": 16
}
```

Subsequent messages are binary chunks containing raw PCM data.

### 3. `/ws/mic` — Browser Microphone (Automatic Fallback)

Connect to `ws://localhost:8000/ws/mic?token=<access_token>&station_id=1` to stream browser microphone audio to the server when WebRTC (`POST /api/webrtc/mic/offer`) is unavailable (e.g., plain HTTP on LAN or strict NAT/UDP failure).

- **Format:** S16LE (signed 16-bit little-endian)
- **Channels:** 1 (mono)
- **Sample rate:** 44100 Hz

The browser sends binary PCM chunks, and the server mixes them into the main output with automatic ducking.

---

## Features

### ✅ Implemented
- **Continuous Playback** with PyAV and NumPy (programmable crossfading)
- **Decoupled Architecture** with Redis (Pub/Sub for events and lists for queues)
- **10Hz Real-Time WebSocket** with full playback status
- **3 WebSockets:** status (JSON), audio (binary PCM), microphone (browser PCM)
- **Full REST API** for playback, library, playlists, scheduler, settings, FX, auth, users, reports, and RSS
- **Cart Wall** (Jingle Panel) with configurable buttons and file assignments
- **Playlist Queue** backed by Redis with drag & drop reordering
- **Scheduler** with one-time and recurring (weekday) events plus immediate execution
- **Visual VU Meter** with 16-segment bars and animations (Framer Motion)
- **Interactive Volume Control**
- **Connection Indicator** with automatic reconnection
- **Dark & Light Studio Themes (WCAG AA+)** tailored for radio automation with CSS `--studio-*-rgb` semantic tokens and persistent user preference
- **100% Bilingual Interface (EN / ES)** with bidirectional live switching across all studio panels, modals, settings, reports, toasts, and navigation
- **Interactive Spotlight Tour** with SVG cutout overlay, automatic tab/modal navigation, and step-by-step operator guidance
- **Cloud-Native Docker Compose** requiring no local audio hardware
- **Music Library** with scanning, Mutagen metadata, search, pagination, and filters
- **Saved Playlists** in PostgreSQL (create, save, load, append, replace, favorites)
- **DSP FX Panel:** parametric EQ, compressor, limiter, EBU R128 normalization
- **Configurable Silence Detector** (play next, repeat, auxiliary playlist)
- **Browser Microphone** with automatic ducking and push-to-talk
- **Configurable Crossfade** (fade in/out, mix point, dB trigger)
- **Configurable File Types** (Music, Commercial, Jingle, Station ID, Voice Track, Bed, Podcast, News)
- **JWT Authentication** with login, refresh, and PIN/password lock/unlock
- **RBAC & Capability-Based Security** (11 granular permissions enforced end-to-end across backend REST/WebSocket `require_permission` guards and frontend `RequirePermission` / capability-gated UI controls)
- **Admin Panel** with user management (create, edit, delete, password reset, granular permissions) and **6 Role Presets** (`Administrator`, `Program Director`, `Live DJ / Operator`, `Traffic / Ads`, `Music Curator`, `Observer`)
- **Default Admin User** created automatically on first startup
- **Configurable Waveform Display**
- **Queue Persistence** in database
- **Intelligent Auto-DJ (Playlist Generator Pro)** with Format Clock rotation and Anti-Repetition logic
- **Stream Recordings** (automatic recording and archive downloads)
- **Reports & Audit** (system reports and statistics)
- **Voice Tracking** (browser recording, normalization, and mixing between tracks)
- **Automatic Teasers** ("Coming Up Next..." hook extraction)
- **Shoutcast/Icecast Broadcast** (in-process PyAV AAC/MP3 encoding, metadata, auto-reconnect)
- **Time & Temperature Announcer (TTS)** using Piper neural voices
- **Royalty Logging** (CSV/XML/JSON compliance exports for BMI, ASCAP, SGAE, SoundExchange)
- **DTMF Tone Triggers** (real-time Goertzel DSP detection on remote audio streams)
- **Automatic Podcast & News Downloads (RSS Fetcher)**
- **Network Relay** (live external Shoutcast/Icecast retransmission with <0.5s local Auto-DJ fallback and auto-recovery, supporting `GLOBAL_RELAY` and `EVENT_RELAY`)
- **Cue Points, Hook Editor, Auto-Trim & PFL** (`hook_in`, `hook_out`, `cue_in_ms`, `intro_ms`, `mix_out_ms`, `cue_out_ms` editing on waveform — accessible both from **Music Library** and via right-click context menu on any track in the live **Playlist** queue — plus automatic silence trimming and local browser PFL pre-listening via HTTP `Range`)
- **Auto-DJ Pro & Hourly Format Clocks** (strict anti-repetition rules by artist, title, genre, and BPM against `playback_logs`, weighted track selection, and hourly clocks with backtiming)
- **Commercial Ad Scheduler** (Hour × Minute schedule grid, campaign date validity, competitor **Category Clash** prevention, automatic intro/outro sweepers, and **Proof of Performance** exports)
- **Advanced Scheduler Commands & Batch Tools** (`enable_autodj`, `disable_autodj`, `start_relay`, `stop_relay`, `play_random_category`, `scan_library`, plus multi-select batch Auto-Trim and metadata updates)
- **External Metadata Webhooks & Public Widgets** (async anti-SSRF JSON/XML/TXT webhook dispatcher and read-only `/api/public/now-playing` & `/api/public/history` endpoints)
- **Multiband Broadcast DSP & FM Presets** (3-band Linkwitz-Riley LR4 crossover, per-band compression, soft `tanh` limiter, and `FM Pop/Hit`, `Talk/News`, `Warm Classic`, `Transparent Broadcast` presets)
- **Visual Segue Editor (3-Track Mix-Minus)** — inspect real transition waveforms, drag Voice Track offset and crossfade overlap directly on the timeline, preview the rendered WAV mix, and save segue settings with your playlists (`playlist_tracks.segue_json`).
- **Voice / Overlay / Teaser Guard** — prevents scheduled overlays, voice tracks, and teasers from talking over each other regardless of which one starts first.
- **AUX 1 & 2 Autocomplete** — type `/` to browse allowed media folders one level at a time, or type a song/artist to search the library.
- **Persistent Studio Layout** — split view and side-panel widths are saved per station in PostgreSQL (`/api/settings/ui`), so the layout stays the same across browsers.
- **Studio Controllers** (Web MIDI and keyboard shortcut mappings via `/api/settings/controllers`)
- **Audience Telemetry** (real-time Icecast listener stats and `/api/reports/audience` analytics)
- **TTS Bulletins & Broadcast Outputs (RDS / TuneIn)** (on-demand/scheduled news & weather bulletins, TuneIn AIR API, and TCP/UDP RDS metadata output)
- **Broadcast Pro Suite** (Multi-Encoder Icecast/Shoutcast streaming, AUX Players, Listener Song Requests with moderation & rate-limiting, and Audit Log CSV export)
- **Cloud Backup (S3 / MinIO)** (archive sync status and on-demand sync via `/api/archive/cloud-sync`)
- **Prometheus Observability** (`/api/metrics` text exposition and `/api/metrics/json` telemetry summary)
- **Live Studio Pro** (Auto Intro sweeper overlay on `intro_ms`, smooth Scheduler overlay ducking, looping Mic Bed with fade-out, and independent browser Main/PFL audio routing via `setSinkId`)
- **Smart Library & Auto-DJ Pro** (background BPM detection, `Power`/`Recurrent`/`Gold` rotation tiers, dynamic rule-based Smart Playlists, and exact SHA-256 + normalized Duplicate Detector)
- **Cloud-Native Bulletins & Public `/embed` Widget** (text RSS/Atom headlines → Piper TTS with optional bed, public `/embed` `<iframe>` widget with `hls.js` + Icecast fallback, and listener Song Requests validated against Auto-DJ separation rules)
- **WebRTC Ultra-Low-Latency Microphone (`<50ms`)** (`aiortc` Opus over UDP with STUN/TURN support via optional `--profile turn`, transparent automatic fallback to `/ws/mic` PCM on HTTP/ICE failure, and `WebRTC • Opus` / `WS • PCM` status badge)
- **Multi-Station (Multi-Tenant) Architecture** (`EngineRegistry` managing isolated per-station `RadioEngine`/`RadioScheduler`/HLS/Redis queues, `StationSwitcher` in header, Admin `Stations` tab, per-station RBAC via `UserStationDB`, and `/embed/[slug]` public widgets with 100% zero-friction default `station_id=1` compatibility)

---

## Automated Testing (100% Docker)

All test suites and coverage inventories are centralized in [`UAT/README.md`](./UAT/README.md) and run inside Docker containers via [`docker-compose.yml`](./docker-compose.yml) profiles (`tests` and `e2e`):

| Suite | Folder | Docker Profile | Commands |
|---|---|---|---|
| **Backend Pytest** (SQLite + `fakeredis`) | [`UAT/backend-pytest/`](./UAT/backend-pytest/README.md) | `tests` | `docker compose --profile tests build uat-tests && docker compose --profile tests run --rm uat-tests` |
| **Playwright E2E** (Chromium + TypeScript) | [`UAT/playwright-e2e/`](./UAT/playwright-e2e/README.md) | `e2e` | `docker compose --profile e2e build playwright-tests && docker compose --profile e2e run --rm playwright-tests` |
| **Legacy Scripts** (diagnostics / migrations) | [`UAT/legacy-scripts/`](./UAT/legacy-scripts/README.md) | Manual | — |

See [`UAT/README.md`](./UAT/README.md) for the complete test inventory and one-command full validation instructions.

---

## Project Structure

```
theradioCC/
├── .env                          # Environment variables
├── Caddyfile                     # Optional HTTPS/WSS reverse proxy (local tls internal)
├── Caddyfile.dns                 # Optional HTTPS/WSS reverse proxy (Cloudflare DNS-01)
├── caddy/Dockerfile              # Custom Caddy build with caddy-dns/cloudflare
├── docker-compose.yml            # Docker orchestration (app + proxy/proxy-dns/tests/e2e profiles)
├── README.md
├── audio/                        # Audio files (mounted in backend)
├── archive/                      # Automatic stream recordings
├── pgdata/                       # PostgreSQL persistent data
├── redis_data/                   # Redis persistent data
├── tts_models/                   # Piper TTS ONNX models
│
├── UAT/                          # Consolidated test suites (100% Docker)
│   ├── README.md                 # Master testing index & coverage inventory
│   ├── backend-pytest/           # Isolated Pytest suite (SQLite + fakeredis)
│   ├── playwright-e2e/           # Playwright E2E suite (TypeScript + Chromium)
│   └── legacy-scripts/           # Historical scripts (audio-diagnostics, migrations, patches)
│
├── backend/
│   ├── Dockerfile
│   ├── requirements.txt
│   ├── run.py                    # Local development entry point
│   ├── app/
│   │   ├── main.py               # FastAPI entry point + lifespan + Swagger (/docs)
│   │   ├── config.py             # Configuration (pydantic-settings)
│   │   ├── database.py           # SQLAlchemy async engine + session + seed
│   │   ├── redis_client.py       # Async Redis connection pool
│   │   │
│   │   ├── auth/                 # JWT authentication & permissions
│   │   │   ├── deps.py           # FastAPI dependencies (get_current_user, require_permission)
│   │   │   ├── jwt.py            # Access & refresh JWT creation/verification
│   │   │   └── password.py       # Password hashing (passlib/bcrypt)
│   │   │
│   │   ├── engine/
│   │   │   ├── radio_engine.py       # PyAV RadioEngine with Redis sync
│   │   │   ├── aux_player.py         # Dual AUX audio players
│   │   │   ├── dsp_processor.py      # DSP pipeline (EQ, Compressor, Limiter, AutoAmp)
│   │   │   ├── dtmf_detector.py      # Goertzel algorithm for DTMF detection
│   │   │   ├── dtmf_manager.py       # DTMF orchestrator (Redis Pub/Sub + AudioLineInput)
│   │   │   └── audio_line_input.py   # PyAV remote stream connection + relay buffer
│   │   │
│   │   ├── models/
│   │   │   ├── models.py         # SQLAlchemy ORM models (including FormatClock, RssFeed, VoiceTrackDB)
│   │   │   ├── ads.py            # AdCampaign, AdSpot, AdScheduleSlot ORM models
│   │   │   ├── royalty_log.py    # Royalty log model
│   │   │   └── schemas.py        # Pydantic models
│   │   │
│   │   ├── services/
│   │   │   ├── redis_queue.py        # Atomic Redis queue management
│   │   │   ├── queue_persistence.py  # DB queue persistence
│   │   │   ├── library_scanner.py    # Library scanning, indexing & Auto-Trim
│   │   │   ├── lufs_scanner.py       # EBU R128 normalization
│   │   │   ├── playlist_generator.py # Auto-DJ Pro (Format Clocks & separation rules)
│   │   │   ├── ad_scheduler.py       # Commercial break builder (Category Clash + sweepers)
│   │   │   ├── audit_logger.py       # System audit logging & CSV export
│   │   │   ├── bpm_detector.py       # Background BPM estimator & batch scanner
│   │   │   ├── cloud_backup.py       # S3/MinIO archive cloud sync
│   │   │   ├── encoder_manager.py    # Multi-encoder Icecast/Shoutcast streaming
│   │   │   ├── hls_streamer.py       # Low-latency HLS (.m3u8 + .ts) segmenter
│   │   │   ├── icecast_stats.py      # Icecast listener telemetry collector
│   │   │   ├── metadata_dispatcher.py # Async HTTP metadata webhook dispatcher
│   │   │   ├── playlist_service.py   # Playlist CRUD
│   │   │   ├── teaser_generator.py   # Automatic teaser generator
│   │   │   ├── rss_fetcher.py        # Async podcast/news downloader worker
│   │   │   ├── stream_archiver.py    # Automatic stream recording
│   │   │   ├── icecast_client.py     # AAC/MP3 streaming to Icecast/Shoutcast
│   │   │   ├── playback_logger.py    # Playback audit logger
│   │   │   ├── royalty_logger.py     # Royalty compliance logger
│   │   │   ├── tts_announcer.py      # Time & temperature announcer (Piper TTS)
│   │   │   └── piper_voices.py       # TTS voice management
│   │   │
│   │   ├── api/
│   │   │   ├── routes.py         # REST API endpoints (playback, queue, scheduler, TTS)
│   │   │   ├── websocket.py      # WebSocket handlers (/ws/status, /ws/audio, /ws/mic)
│   │   │   ├── library.py        # Library endpoints
│   │   │   ├── settings.py       # Settings endpoints
│   │   │   ├── cartwall.py       # Cart Wall endpoints
│   │   │   ├── auto_dj.py        # Auto-DJ, Format Clocks & Teaser endpoints
│   │   │   ├── ads.py            # Commercial Ad Scheduler & Proof of Performance endpoints
│   │   │   ├── broadcast_pro.py  # Multi-Encoder, AUX Players, Song Requests & Audit Logs
│   │   │   ├── metadata.py       # Metadata webhooks, RDS/TuneIn & public widget endpoints
│   │   │   ├── metrics.py        # Prometheus & JSON observability endpoints
│   │   │   ├── playlists.py      # Playlist endpoints
│   │   │   ├── fx.py             # DSP/FX endpoints
│   │   │   ├── auth.py           # Authentication endpoints
│   │   │   ├── users.py          # User management endpoints
│   │   │   ├── archive.py        # Stream recording endpoints (with Path Traversal protection)
│   │   │   ├── reports.py        # Reports & royalty endpoints
│   │   │   ├── voicetrack.py     # Voice Tracking endpoints
│   │   │   └── rss.py            # RSS feed endpoints (with anti-SSRF protection)
│   │   │
│   │   └── scheduler/
│   │       └── scheduler.py      # Event scheduler (time + DTMF)
│   │
│   └── ...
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
        │   ├── embed/            # Public embeddable <iframe> widget (hls.js + Song Requests)
        │   ├── layout.tsx        # Root layout (AuthProvider + SettingsProvider)
        │   ├── page.tsx          # Main page (3-panel studio layout)
        │   └── globals.css       # Global styles + Tailwind
        │
        ├── components/
        │   ├── AdminPanel.tsx    # User administration panel
        │   ├── AuditLogPanel.tsx
        │   ├── AuxPlayersPanel.tsx
        │   ├── CartWall.tsx
        │   ├── ConfirmDialog.tsx
        │   ├── ConnectionIndicator.tsx
        │   ├── GettingStartedTour.tsx
        │   ├── HookEditorPanel.tsx
        │   ├── LockScreen.tsx    # Lock screen (PIN/password)
        │   ├── LoginScreen.tsx   # Login screen
        │   ├── MicrophoneButton.tsx
        │   ├── MusicLibraryPanel.tsx
        │   ├── NowPlaying.tsx
        │   ├── PlaylistQueue.tsx
        │   ├── ReportsPanel.tsx
        │   ├── RoyaltyReportsPanel.tsx
        │   ├── SavedPlaylistsPanel.tsx
        │   ├── SchedulerPanel.tsx
        │   ├── SegueEditorModal.tsx
        │   ├── SettingsMenu.tsx
        │   ├── SongRequestsPanel.tsx
        │   ├── StudioUtilityBar.tsx
        │   ├── TeaserPanel.tsx
        │   ├── TransportControls.tsx
        │   ├── VoiceTrackManager.tsx
        │   ├── VoiceTrackerPanel.tsx
        │   ├── VolumeControl.tsx
        │   ├── VuMeterDisplay.tsx
        │   ├── VuMeterPopover.tsx
        │   ├── WaveformDisplay.tsx
        │   │
        │   ├── layout/           # Layout components
        │   │   └── ResizablePanel.tsx
        │   │
        │   ├── settings/         # 17 Settings panels (Drawer)
        │   │   ├── AdSchedulerPanel.tsx
        │   │   ├── AutoDjPanel.tsx
        │   │   ├── BroadcastPanel.tsx
        │   │   ├── ControllerSettingsPanel.tsx
        │   │   ├── CrossfadePanel.tsx
        │   │   ├── FxPanel.tsx
        │   │   ├── LibrarySettingsPanel.tsx
        │   │   ├── MicrophonePanel.tsx
        │   │   ├── NetworkRelayPanel.tsx
        │   │   ├── ReportGeneratorPanel.tsx
        │   │   ├── ReportsAndAuditPanel.tsx
        │   │   ├── RssFeedsSettingsPanel.tsx
        │   │   ├── SilenceDetectorPanel.tsx
        │   │   ├── StreamArchivePanel.tsx
        │   │   ├── TimeTempPanel.tsx
        │   │   ├── TroubleshootingPanel.tsx
        │   │   └── WaveformSettingsPanel.tsx
        │   │
        │   └── ui/               # Reusable UI components
        │       ├── ConfirmDialog.tsx
        │       ├── Drawer.tsx
        │       ├── ErrorBoundary.tsx
        │       └── Popover.tsx
        │
        ├── hooks/                # Custom hooks
        │
        └── lib/                  # Utilities and contexts
            ├── types.ts          # Shared TypeScript types
            ├── AuthContext.tsx   # Auth context + automatic Bearer JWT interceptor
            ├── I18nContext.tsx   # Bilingual EN/ES context
            ├── RadioStore.ts     # Client studio state store
            ├── RequirePermission.tsx
            ├── SettingsContext.tsx
            ├── ToastContext.tsx
            ├── i18n/             # Translation dictionaries
            ├── useAudioStream.ts
            ├── usePlaylists.ts
            ├── useRadioWebSocket.ts
            ├── useReports.ts
            ├── useStreamArchive.ts
            └── useStudioController.ts
```

---

## Local Development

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

If you see the following warning in Redis logs when running `docker compose up`:
`WARNING Memory overcommit must be enabled! Without it, a background save or replication may fail...`

Redis needs unrestricted kernel memory allocation to perform background saves (`BGSAVE`) reliably.
To fix this on your Linux host (outside the Docker container):

1. **Temporary fix** (until next reboot):
   ```bash
   sudo sysctl vm.overcommit_memory=1
   ```

2. **Permanent fix** (persists across reboots):
   ```bash
   echo 'vm.overcommit_memory = 1' | sudo tee -a /etc/sysctl.conf
   sudo sysctl -p
   ```

### ⚠️ Troubleshooting: Muffled, Metallic, or Crackling Audio (FX - DSP Effects)

If audio sounds **muffled**, **metallic** (robotic distortion), or has **constant crackling**, the Compressor or AutoAmp in the FX panel may be misconfigured.

---

#### 🛠️ 1. Compressor (Metallic sound / distortion)

**🔴 Why it happened**

Digital audio waves oscillate above and below zero thousands of times per second. The original implementation read each individual sample (`abs(x[i])`) to decide whether to compress, causing gain to jump rapidly every zero-crossing and processing L/R channels independently.

**🟢 How it was fixed**

The compressor now tracks the **true stereo envelope** (linked L/R peak per frame) and applies identical gain reduction to both channels.

**Recommended Compressor values:**
| Parameter | Value | Description |
|---|---|---|
| `Threshold` | `-16 dB` | Compression threshold |
| `Ratio` | `2.0 :1` | Compression smoothness |
| `Attack` | `10 ms` | Reaction speed |
| `Release` | `100 ms` | Recovery time |
| `Makeup Gain` | `0 dB` | **Keep at 0 dB to avoid clipping!** |
| `Knee` | `6 dB` | Soft knee transition |

> **⚠️ Important:** The Compressor starts **disabled** by default. Enable it from the FX panel only if needed.

---

#### 🛠️ 2. AutoAmp (Clicks and "Zipper Noise")

**🔴 Why it happened**

Audio is processed in 1024-sample chunks (~23 ms). Applying a flat gain step per chunk caused abrupt amplitude discontinuities at chunk boundaries ("zipper noise").

**🟢 How it was fixed**

Linear gain interpolation (`np.linspace(start_gain_linear, end_gain_linear, len(x), dtype=np.float32)`) was implemented across each chunk so transitions between chunks are completely smooth.

**Recommended AutoAmp values:**
| Parameter | Value | Description |
|---|---|---|
| `Target RMS` | `-16 dB` | Target output level |
| `Attack` | `200 ms` | Gain increase speed |
| `Release` | `2000 ms` | Gain decrease speed |
| `Max Gain` | `+9 dB` | Maximum boost limit |
| `Min Gain` | `-9 dB` | Maximum attenuation limit |

> **⚠️ Important:** AutoAmp starts **disabled** by default. Enable it from the FX panel only if needed.

---

#### 🛠️ 3. Double Volume Application (Muffled audio)

**🔴 Why it happened**

Volume was applied **twice**: once inside `PyAVPlayer.read_chunk()` and again in the `RadioEngine` streaming loop (`0.85 × 0.85 = 0.7225`, losing ~2.8 dB).

**🟢 How it was fixed**

Removed the duplicate volume multiplication in the streaming loop so volume is applied only once.

---

#### 🔄 How to Reset FX to Defaults

1. Open **Settings → FX - DSP Effects**
2. Click **🔄 Reset**
3. Confirm **"Yes, Reset"**

Or via terminal:

```bash
docker exec cloud-radio-alom-db psql -U alom -d cloud_radio_alom -c "DELETE FROM dsp_config;"
docker compose restart backend
```

---

### ⚠️ Troubleshooting: `layout.js:61 Uncaught SyntaxError: Invalid or unexpected token`

This error occurs **only in development mode** (`npm run dev`) due to a corrupted Next.js incremental cache in `.next/`.

**Quick fix:**
```bash
docker exec cloud-radio-alom-frontend sh -c "rm -rf /app/.next"
# Then reload the browser page (F5)
```

---

## License

**GNU Affero General Public License v3 (AGPL v3)**

Copyright © 2026 Cloud Radio ALOM

This program is free software: you can redistribute it and/or modify it under the terms of the **GNU Affero General Public License** as published by the Free Software Foundation, either version 3 of the License, or (at your option) any later version.

This program is distributed in the hope that it will be useful, but **WITHOUT ANY WARRANTY**; without even the implied warranty of **MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE**.

See [LICENSE](LICENSE) for details, or visit https://www.gnu.org/licenses/agpl-3.0.html
