"""
Scheduler module - inspired by ALOM scheduler.

Handles time-based events and DTMF-triggered events:
- Playing tracks/playlists at specific times
- One-time scheduled ads with overlay (mix over current audio)
- Generating playlists
- Inserting ad blocks
- Volume changes
- Fade out/stop commands
- DTMF tone-triggered events (via Redis Pub/Sub)
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime, timedelta
from typing import List, Optional, Dict, Any
from dataclasses import dataclass, field

from app.engine.radio_engine import get_engine
from app.models.schemas import SchedulerEvent as SchedulerEventSchema

logger = logging.getLogger(__name__)


@dataclass
class ScheduledEvent:
    """Internal representation of a scheduled event."""
    id: str
    name: str
    action: str
    filename: Optional[str]
    hour: int
    minute: int
    second: int = 0
    days_of_week: List[int] = field(default_factory=list)
    scheduled_at: Optional[datetime] = None  # One-time exact datetime
    end_date: Optional[datetime] = None
    intro_file: Optional[str] = None
    outro_file: Optional[str] = None
    repeat_interval_min: Optional[int] = None
    repeat_count: Optional[int] = None
    enabled: bool = True
    overlay: bool = False
    playlist_volume: Optional[float] = None
    do_not_run_if_stopped: bool = False
    run_immediately: bool = False
    pause_playlist: bool = False
    shuffle_before_insert: bool = False
    insert_position: str = "queue_after_current"
    # ─── DTMF fields ────────────────────────────────────────────
    trigger_type: str = "time"          # "time" | "dtmf"
    dtmf_sequence: Optional[str] = None # Secuencia esperada (ej. "*45#")
    dtmf_action: str = "play_local"     # Acción relay al disparar DTMF:
                                        #   "play_local"     → relay_crossfade_to_local() ANTES de ejecutar
                                        #   "return_to_relay" → relay_crossfade_to_relay() DESPUÉS de ejecutar
                                        #   "none"           → No tocar el relay
    # ─── Internal state ─────────────────────────────────────────
    _repeat_remaining: Optional[int] = None
    _executed: bool = False  # Track if one-time event has been executed


class RadioScheduler:
    """
    Event scheduler for radio automation.

    Supports two types of triggers:
    - "time":  Traditional time-based events (recurring or one-time)
    - "dtmf":  Events triggered by DTMF tone sequences detected in the
               audio input stream. These are "armed" and wait for a
               Redis Pub/Sub notification from the DTMFManager.

    Architecture:
      Time events:  Checked every 5s by _scheduler_loop → _check_events
      DTMF events:  Listened via Redis Pub/Sub in _redis_dtmf_listener
    """

    def __init__(self):
        self._events: List[ScheduledEvent] = []
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._dtmf_listener_task: Optional[asyncio.Task] = None
        self._manual_mode = False
        # Redis connection for DTMF Pub/Sub (lazy-initialized)
        self._redis_pubsub: Optional[Any] = None

    # ─── Redis helpers ──────────────────────────────────────────

    def _get_redis(self):
        """Get or create a Redis connection for Pub/Sub."""
        if self._redis_pubsub is None:
            try:
                import redis as redis_lib
                from app.config import settings
                self._redis_pubsub = redis_lib.Redis(
                    host=settings.redis_host,
                    port=settings.redis_port,
                    decode_responses=True,
                )
            except Exception as e:
                logger.error(f"Failed to connect to Redis for DTMF Pub/Sub: {e}")
                self._redis_pubsub = None
        return self._redis_pubsub

    def _publish_dtmf_event(self, channel: str, payload_dict: dict):
        """Publish DTMF registration/unregistration via shared async Redis when loop is active."""
        payload = json.dumps(payload_dict)
        try:
            loop = asyncio.get_running_loop()
            from app.redis_client import get_redis
            async_redis = get_redis()
            if async_redis is not None:
                loop.create_task(async_redis.publish(channel, payload))
                return
        except RuntimeError:
            pass

        r = self._get_redis()
        if r is not None:
            try:
                r.publish(channel, payload)
            except Exception as e:
                logger.error(f"Error publicando {channel}: {e}")

    def _publish_dtmf_register(self, event_id: str, sequence: str):
        """Publica un registro de secuencia DTMF en Redis para el DTMFManager."""
        self._publish_dtmf_event("dtmf:register", {"event_id": event_id, "sequence": sequence})

    def _publish_dtmf_unregister(self, event_id: str):
        """Publica una baja de secuencia DTMF en Redis para el DTMFManager."""
        self._publish_dtmf_event("dtmf:unregister", {"event_id": event_id})

    # ─── Event management ───────────────────────────────────────

    def add_event(self, event: SchedulerEventSchema) -> ScheduledEvent:
        """Add a new scheduled event."""
        se = ScheduledEvent(
            id=event.id or str(uuid.uuid4()),
            name=event.name,
            action=event.action,
            filename=event.filename,
            hour=event.hour,
            minute=event.minute,
            second=event.second,
            days_of_week=event.days_of_week,
            scheduled_at=event.scheduled_at,
            end_date=event.end_date,
            intro_file=event.intro_file,
            outro_file=event.outro_file,
            repeat_interval_min=event.repeat_interval_min,
            repeat_count=event.repeat_count,
            enabled=event.enabled,
            overlay=event.overlay,
            playlist_volume=event.playlist_volume,
            do_not_run_if_stopped=event.do_not_run_if_stopped,
            run_immediately=event.run_immediately,
            pause_playlist=event.pause_playlist,
            shuffle_before_insert=event.shuffle_before_insert,
            insert_position=event.insert_position,
            # ─── DTMF ───────────────────────────────────────────
            trigger_type=getattr(event, 'trigger_type', 'time'),
            dtmf_sequence=getattr(event, 'dtmf_sequence', None),
            _repeat_remaining=event.repeat_count,
            _executed=False,
        )
        self._events.append(se)

        # Si es un evento DTMF, registrarlo en caliente vía Redis
        if se.trigger_type == "dtmf" and se.dtmf_sequence and se.enabled:
            self._publish_dtmf_register(se.id, se.dtmf_sequence)

        if se.scheduled_at:
            logger.info(f"One-time event added: {se.name} at {se.scheduled_at}")
        elif se.trigger_type == "dtmf":
            logger.info(f"DTMF event added: {se.name} (seq={se.dtmf_sequence})")
        else:
            logger.info(f"Scheduler event added: {se.name} at {se.hour:02d}:{se.minute:02d}")
        return se

    def add_one_time_event(self, name: str, filename: str,
                           scheduled_at: datetime, overlay: bool = True,
                           intro_file: Optional[str] = None,
                           outro_file: Optional[str] = None,
                           end_date: Optional[datetime] = None,
                           event_id: Optional[str] = None,
                           action: str = "play",
                           enabled: bool = True,
                           do_not_run_if_stopped: bool = False,
                           run_immediately: bool = False,
                           pause_playlist: bool = False,
                           playlist_volume: Optional[float] = None,
                           shuffle_before_insert: bool = False,
                           insert_position: str = "queue_after_current",
                           trigger_type: str = "time",
                           dtmf_sequence: Optional[str] = None) -> ScheduledEvent:
        """Add a one-time scheduled event (supports play, say_time_temp, stop, etc.)."""
        se = ScheduledEvent(
            id=event_id or str(uuid.uuid4()),
            name=name,
            action=action or "play",
            filename=filename,
            hour=scheduled_at.hour,
            minute=scheduled_at.minute,
            second=scheduled_at.second,
            scheduled_at=scheduled_at,
            end_date=end_date,
            intro_file=intro_file,
            outro_file=outro_file,
            enabled=enabled,
            overlay=overlay,
            playlist_volume=playlist_volume,
            do_not_run_if_stopped=do_not_run_if_stopped,
            run_immediately=run_immediately,
            pause_playlist=pause_playlist,
            shuffle_before_insert=shuffle_before_insert,
            insert_position=insert_position,
            trigger_type=trigger_type,
            dtmf_sequence=dtmf_sequence,
            _executed=False,
        )
        self._events.append(se)
        logger.info(f"One-time event added: {name} ({se.action}) at {scheduled_at}")
        return se

    def register_db_event(self, db_event) -> Optional[ScheduledEvent]:
        """Register (or re-register) a SchedulerEventDB row into the in-memory scheduler preserving all fields."""
        self.remove_event(db_event.id)
        if db_event.scheduled_at is not None:
            return self.add_one_time_event(
                name=db_event.name,
                filename=db_event.filename or "",
                scheduled_at=db_event.scheduled_at,
                overlay=bool(db_event.overlay),
                intro_file=db_event.intro_file,
                outro_file=db_event.outro_file,
                end_date=db_event.end_date,
                event_id=db_event.id,
                action=db_event.action or "play",
                enabled=bool(db_event.enabled),
                do_not_run_if_stopped=bool(db_event.do_not_run_if_stopped),
                run_immediately=bool(db_event.run_immediately),
                pause_playlist=bool(db_event.pause_playlist),
                playlist_volume=db_event.playlist_volume,
                shuffle_before_insert=bool(db_event.shuffle_before_insert),
                insert_position=db_event.insert_position or "queue_after_current",
                trigger_type=getattr(db_event, "trigger_type", "time") or "time",
                dtmf_sequence=getattr(db_event, "dtmf_sequence", None),
            )
        if db_event.days_of_week and db_event.days_of_week != "0000000":
            se = SchedulerEventSchema(
                id=db_event.id,
                name=db_event.name,
                action=db_event.action or "play",
                filename=db_event.filename,
                hour=db_event.hour,
                minute=db_event.minute,
                second=db_event.second,
                days_of_week=[i for i, c in enumerate(db_event.days_of_week) if c == "1"],
                overlay=bool(db_event.overlay),
                enabled=bool(db_event.enabled),
                insert_position=db_event.insert_position or "queue_after_current",
                run_immediately=bool(db_event.run_immediately),
                pause_playlist=bool(db_event.pause_playlist),
                playlist_volume=db_event.playlist_volume,
                shuffle_before_insert=bool(db_event.shuffle_before_insert),
                do_not_run_if_stopped=bool(db_event.do_not_run_if_stopped),
                repeat_interval_min=db_event.repeat_interval_min,
                repeat_count=db_event.repeat_count,
                intro_file=db_event.intro_file,
                outro_file=db_event.outro_file,
                trigger_type=getattr(db_event, "trigger_type", "time") or "time",
                dtmf_sequence=getattr(db_event, "dtmf_sequence", None),
            )
            return self.add_event(se)
        return None

    def remove_event(self, event_id: str) -> bool:
        """Remove an event by ID. Si es DTMF, dar de baja en Redis."""
        for i, e in enumerate(self._events):
            if e.id == event_id:
                # Dar de baja en Redis si es DTMF
                if e.trigger_type == "dtmf":
                    self._publish_dtmf_unregister(event_id)
                self._events.pop(i)
                logger.info(f"Scheduler event removed: {e.name}")
                return True
        return False

    def get_events(self) -> List[ScheduledEvent]:
        """Get all scheduled events."""
        return self._events

    def set_manual_mode(self, manual: bool):
        """Enable/disable manual mode."""
        self._manual_mode = manual
        logger.info(f"Scheduler manual mode: {'ON' if manual else 'OFF'}")

    # ─── Lifecycle ──────────────────────────────────────────────

    async def start(self):
        """Start the scheduler loop and the DTMF Redis listener."""
        if self._running:
            return
        self._running = True

        # ─── Inicializar DTMF Manager del Engine ────────────────
        try:
            engine = get_engine()
            engine.init_dtmf_manager()
            logger.info("DTMFManager inicializado desde el Scheduler")
        except Exception as e:
            logger.error(f"Error inicializando DTMFManager: {e}")

        # ─── Cargar eventos DTMF activos desde BD ───────────────
        await self._load_active_dtmf_events()

        # ─── Lanzar listener de Redis para DTMF ─────────────────
        self._dtmf_listener_task = asyncio.create_task(self._redis_dtmf_listener())
        logger.info("DTMF Redis listener iniciado")

        # ─── Lanzar bucle de reloj para eventos de tiempo ───────
        self._task = asyncio.create_task(self._scheduler_loop())
        logger.info("Scheduler started")

    async def _load_active_dtmf_events(self):
        """
        Consulta la base de datos y registra en el engine todos los
        eventos activos con trigger_type == "dtmf".
        """
        try:
            from app.database import get_session_sync
            from app.models.models import SchedulerEventDB
            from sqlalchemy import select

            session_maker = get_session_sync()
            async with session_maker() as session:
                result = await session.execute(
                    select(SchedulerEventDB).where(
                        SchedulerEventDB.trigger_type == "dtmf",
                        SchedulerEventDB.enabled == True,
                    )
                )
                db_events = result.scalars().all()

            engine = get_engine()
            count = 0
            for db_ev in db_events:
                if db_ev.dtmf_sequence:
                    engine.register_dtmf_event(db_ev.id, db_ev.dtmf_sequence)
                    # También agregar a la lista interna del scheduler
                    from app.models.schemas import SchedulerEvent as SchedulerEventSchema
                    se = SchedulerEventSchema(
                        id=db_ev.id,
                        name=db_ev.name,
                        action=db_ev.action,
                        filename=db_ev.filename,
                        hour=db_ev.hour,
                        minute=db_ev.minute,
                        second=db_ev.second,
                        days_of_week=[i for i, c in enumerate(db_ev.days_of_week) if c == '1'],
                        overlay=db_ev.overlay,
                        enabled=db_ev.enabled,
                        trigger_type="dtmf",
                        dtmf_sequence=db_ev.dtmf_sequence,
                    )
                    self.add_event(se)
                    count += 1

            logger.info(f"Cargados {count} eventos DTMF activos desde la BD")
        except Exception as e:
            logger.error(f"Error cargando eventos DTMF activos: {e}")

    async def stop(self):
        """Stop the scheduler loop and DTMF listener."""
        self._running = False
        if self._task:
            self._task.cancel()
            self._task = None
        if self._dtmf_listener_task:
            self._dtmf_listener_task.cancel()
            self._dtmf_listener_task = None
        # Detener el DTMFManager del engine
        try:
            engine = get_engine()
            engine.stop_dtmf_manager()
        except Exception as e:
            logger.error(f"Error deteniendo DTMFManager: {e}")
        logger.info("Scheduler stopped")

    # ─── Time-based scheduler loop ──────────────────────────────

    async def check_missed_events(self):
        """Check for missed recurring events (within last 5 minutes).
        Should be called after loading events from database on startup."""
        now = datetime.now()
        for event in self._events:
            if not event.enabled or event.scheduled_at is not None:
                continue
            if event.trigger_type == "dtmf":
                continue  # Los eventos DTMF no se pierden, están armados
            if not event.days_of_week:
                continue
            # Convert: our days_of_week uses 0=Sun..6=Sat, Python weekday() uses 0=Mon..6=Sun
            py_weekday = (now.weekday() + 1) % 7
            if py_weekday not in event.days_of_week:
                continue
            # Check if event time was within the last 5 minutes
            event_seconds = event.hour * 3600 + event.minute * 60 + event.second
            now_seconds = now.hour * 3600 + now.minute * 60 + now.second
            diff_seconds = now_seconds - event_seconds
            if 0 <= diff_seconds <= 300:  # Within last 5 minutes
                logger.info(f"Missed recurring event detected: {event.name} at {event.hour:02d}:{event.minute:02d} (was {diff_seconds}s ago)")
                engine = get_engine()
                await self._execute_event(event, engine)
                event._executed = True

    async def _scheduler_loop(self):
        """Main scheduler loop - 1-second tick for second-level accuracy and AdScheduleSlots."""
        while self._running:
            try:
                now = datetime.now()
                await self._check_events(now)
                await asyncio.sleep(1)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Scheduler loop error: {e}")
                await asyncio.sleep(1)

    async def _check_events(self, now: datetime):
        """Check if any time-based events should run at the current time.
        Los eventos con trigger_type == "dtmf" son ignorados aquí porque
        se manejan de forma reactiva vía Redis Pub/Sub."""
        if self._manual_mode:
            return

        engine = get_engine()

        # Evaluate AdScheduleSlots once per minute
        minute_key = (now.year, now.month, now.day, now.hour, now.minute)
        if getattr(self, "_last_ad_minute", None) != minute_key:
            self._last_ad_minute = minute_key
            try:
                from app.database import get_session_sync
                from app.services.ad_scheduler import get_due_ad_spots
                from app.services.redis_queue import add_to_queue
                sf = get_session_sync()
                if sf is not None:
                    async with sf() as session:
                        spots = await get_due_ad_spots(session, now.hour, now.minute)
                        for spot in spots:
                            if getattr(spot, "filepath", None):
                                await add_to_queue(spot.filepath, is_scheduled=True)
            except Exception as exc:
                logger.debug(f"AdScheduleSlot check error: {exc}")

        # Reset _executed flag for recurring events when minute changes (or repeat_interval_min elapses)
        for event in self._events:
            if event.trigger_type == "dtmf":
                continue  # No depende del reloj
            if getattr(event, "end_date", None) and now > event.end_date:
                event.enabled = False
                continue
            if event.scheduled_at is None and event._executed:
                if event.repeat_interval_min and getattr(event, "_last_run_at", None):
                    if (now - event._last_run_at).total_seconds() >= event.repeat_interval_min * 60:
                        if event._repeat_remaining is None or event._repeat_remaining > 0:
                            event._executed = False
                elif now.hour != event.hour or now.minute != event.minute:
                    event._executed = False

        for event in self._events:
            if not event.enabled:
                continue

            # ── Ignorar eventos DTMF ────────────────────────────
            # Estos eventos no dependen del reloj. Son disparados
            # de forma reactiva por _redis_dtmf_listener() cuando
            # el DTMFManager detecta la secuencia en el audio.
            if event.trigger_type == "dtmf":
                continue

            # Check one-time events first (exact datetime match)
            if event.scheduled_at is not None:
                if event._executed:
                    continue
                # Check if scheduled time has passed (within 10 second window)
                time_diff = (now - event.scheduled_at).total_seconds()
                if 0 <= time_diff < 10:  # Within 10 second window
                    event._executed = True
                    # Auto-disable after execution
                    event.enabled = False
                    asyncio.create_task(self._execute_event(event, engine))
                continue

            # Check day of week for recurring events
            if event.days_of_week:
                # Convert: our days_of_week uses 0=Sun..6=Sat, Python weekday() uses 0=Mon..6=Sun
                py_weekday = (now.weekday() + 1) % 7  # Convert to Sun=0..Sat=6
                if py_weekday not in event.days_of_week:
                    continue

            # Check time for recurring events (respecting second)
            is_repeat_due = bool(event.repeat_interval_min and getattr(event, "_last_run_at", None) and not event._executed)
            if (now.hour == event.hour and now.minute == event.minute and now.second >= (event.second or 0)) or is_repeat_due:
                if event._executed:
                    continue
                event._executed = True
                event._last_run_at = now
                asyncio.create_task(self._execute_event(event, engine))

    # ─── DTMF Redis Listener ────────────────────────────────────

    async def _redis_dtmf_listener(self):
        """
        Tarea asíncrona en segundo plano que se suscribe al canal
        Redis "dtmf:match". Cuando el DTMFManager detecta una
        secuencia válida, publica un mensaje JSON en este canal
        con el formato: {"event_id": "...", "sequence": "...", "timestamp": ...}

        El scheduler busca el evento por event_id y lo ejecuta
        inmediatamente.
        """
        import redis.asyncio as redis_async
        from app.config import settings

        while self._running:
            try:
                r = redis_async.Redis(
                    host=settings.redis_host,
                    port=settings.redis_port,
                    decode_responses=True,
                )
                pubsub = r.pubsub()
                await pubsub.subscribe("dtmf:match")
                logger.info("DTMF Redis listener suscrito al canal 'dtmf:match'")

                async for message in pubsub.listen():
                    if not self._running:
                        break
                    if message["type"] != "message":
                        continue

                    try:
                        data = json.loads(message["data"])
                        event_id = data.get("event_id")
                        sequence = data.get("sequence", "")
                        timestamp = data.get("timestamp", 0)

                        logger.info(
                            f"DTMF match recibido: event_id={event_id}, "
                            f"sequence='{sequence}', timestamp={timestamp}"
                        )

                        # Buscar el evento en la lista interna
                        event = None
                        for ev in self._events:
                            if ev.id == event_id:
                                event = ev
                                break

                        if event is None:
                            logger.warning(
                                f"Evento DTMF no encontrado en scheduler: {event_id}"
                            )
                            continue

                        if not event.enabled:
                            logger.debug(
                                f"Evento DTMF {event.name} está deshabilitado, ignorando"
                            )
                            continue

                        engine = get_engine()

                        # ─── Acción Relay según dtmf_action ──────────────
                        # Antes de ejecutar el evento, si la acción es
                        # "play_local", hacemos crossfade relay → local
                        # para cortar la cadena nacional y reproducir
                        # contenido local (ej. bloque comercial).
                        if event.dtmf_action == "play_local":
                            logger.info(
                                f"[AUDITORÍA DTMF] Secuencia '{sequence}' "
                                f"disparó evento '{event.name}' (id={event_id}). "
                                f"Ejecutando relay_crossfade_to_local()"
                            )
                            engine.relay_crossfade_to_local()

                        # Ejecutar el evento (reproducir contenido local)
                        await self._execute_event(event, engine)

                        # ─── Retorno a Relay ─────────────────────────────
                        # Si la acción es "return_to_relay", después de
                        # ejecutar el evento hacemos crossfade local → relay
                        # para restaurar la cadena nacional.
                        if event.dtmf_action == "return_to_relay":
                            logger.info(
                                f"[AUDITORÍA DTMF] Secuencia '{sequence}' "
                                f"disparó retorno a relay desde evento "
                                f"'{event.name}' (id={event_id}). "
                                f"Ejecutando relay_crossfade_to_relay()"
                            )
                            engine.relay_crossfade_to_relay()

                        # Si es un evento one-time (sin recurrencia),
                        # marcarlo como ejecutado y deshabilitarlo
                        if event.scheduled_at is not None:
                            event._executed = True
                            event.enabled = False
                            logger.info(
                                f"Evento DTMF one-time ejecutado: {event.name}"
                            )

                    except json.JSONDecodeError as e:
                        logger.error(f"Error decodificando mensaje DTMF: {e}")
                    except Exception as e:
                        logger.error(f"Error procesando match DTMF: {e}")

                await pubsub.close()
                await r.aclose()

            except redis_async.ConnectionError as e:
                logger.error(f"Error de conexión Redis en DTMF listener: {e}")
                await asyncio.sleep(5)
            except asyncio.CancelledError:
                logger.info("DTMF Redis listener cancelado")
                break
            except Exception as e:
                logger.error(f"Error en DTMF Redis listener: {e}")
                await asyncio.sleep(5)

    # ─── Event execution ────────────────────────────────────────

    async def _wait_for_voice_channel_free(
        self,
        engine,
        timeout_sec: float = 45.0,
        guard_window_sec: float = 5.0,
        poll_interval_sec: float = 0.25,
    ) -> None:
        """Wait until any active/imminent voice track, teaser, or overlay finishes before starting a new overlay."""
        is_vt_active = getattr(engine, "is_voice_track_active", None)
        is_vt_imminent = getattr(engine, "is_voice_track_imminent", None)
        is_overlay_active = getattr(engine, "is_overlay_active", None)
        is_teaser_active = getattr(engine, "is_teaser_active", None)
        if not any(callable(fn) for fn in (is_vt_active, is_vt_imminent, is_overlay_active, is_teaser_active)):
            return

        loop = asyncio.get_running_loop()
        deadline = loop.time() + max(0.0, timeout_sec)
        waited = False

        while loop.time() < deadline:
            busy = (
                (callable(is_vt_active) and is_vt_active() is True)
                or (callable(is_vt_imminent) and is_vt_imminent(guard_window_sec) is True)
                or (callable(is_overlay_active) and is_overlay_active() is True)
                or (callable(is_teaser_active) and is_teaser_active() is True)
            )
            if not busy:
                if waited:
                    logger.info("Voice channel free; resuming deferred scheduled overlay")
                return
            if not waited:
                logger.info("Voice channel busy (voice track/overlay); deferring scheduled overlay")
                waited = True
            await asyncio.sleep(poll_interval_sec)

        logger.warning("Timed out waiting for voice channel; proceeding with scheduled overlay")

    async def _execute_event(self, event: ScheduledEvent, engine):
        """Execute a scheduled event."""
        logger.info(f"Executing scheduled event: {event.name} ({event.action})")

        try:
            if event.action == "play" and event.filename:
                # Check do_not_run_if_stopped
                if event.do_not_run_if_stopped and not engine.get_status().is_playing:
                    logger.info(f"Skipping event {event.name}: playlist is stopped")
                    return

                # Play intro first if specified
                if event.intro_file:
                    logger.info(f"Playing intro: {event.intro_file}")
                    engine.play_cart(event.intro_file)

                if event.overlay:
                    await self._wait_for_voice_channel_free(engine)
                    # Play as overlay (cart) - mixes over current audio with smooth ducking
                    logger.info(f"Playing overlay: {event.filename}")
                    duck_vol = event.playlist_volume if event.playlist_volume is not None else 0.25
                    engine.play_cart(
                        event.filename,
                        duck_volume=duck_vol,
                        pause_playlist=event.pause_playlist,
                        fade_duration_ms=300,
                    )
                else:
                    # Add to queue and play
                    logger.info(f"Inserting track/playlist: {event.filename}")
                    engine.insert_track(
                        event.filename,
                        position=event.insert_position,
                        run_immediately=event.run_immediately,
                        shuffle=event.shuffle_before_insert,
                        pause_playlist=event.pause_playlist
                    )

                # Play outro after a short delay if specified
                if event.outro_file:
                    async def _play_outro():
                        await asyncio.sleep(2)
                        engine.play_cart(event.outro_file)
                    asyncio.create_task(_play_outro())

            elif event.action == "stop":
                engine.stop()

            elif event.action == "fadeout":
                engine.stop(fade_out_ms=3000)

            elif event.action == "setvol":
                if event.playlist_volume is not None:
                    engine.set_volume(event.playlist_volume)

            elif event.action == "next":
                engine.next()

            elif event.action == "pause":
                engine.pause()

            elif event.action == "say_time_temp":
                # Trigger Time & Temp TTS announcement
                if event.do_not_run_if_stopped and not engine.get_status().is_playing:
                    logger.info(f"Skipping say_time_temp event {event.name}: playlist is stopped")
                    return

                logger.info(f"Executing Time & Temp announcement: {event.name}")
                try:
                    from app.database import get_session_sync
                    from app.services.tts_announcer import get_tts_announcement

                    session_maker = get_session_sync()
                    async with session_maker() as session:
                        wav_path, metadata, tts_config = await get_tts_announcement(session)

                    if wav_path and tts_config:
                        if event.overlay:
                            await self._wait_for_voice_channel_free(engine)
                            engine.play_tts_announcement(wav_path, config=tts_config)
                            logger.info(f"Time & Temp announcement played as overlay: {metadata}")
                        else:
                            engine.insert_track(
                                wav_path,
                                position=event.insert_position,
                                run_immediately=event.run_immediately,
                                shuffle=event.shuffle_before_insert,
                                pause_playlist=event.pause_playlist,
                            )
                            logger.info(f"Time & Temp announcement queued ({event.insert_position}): {metadata}")
                    else:
                        logger.error("Failed to generate Time & Temp announcement")
                except Exception as e:
                    logger.error(f"Error in say_time_temp event: {e}")

            elif event.action == "generate":
                from app.database import get_session_sync
                from app.services.playlist_generator import generator
                from app.services.redis_queue import add_to_queue
                sf = get_session_sync()
                if sf is not None:
                    count = 4
                    try:
                        count = max(1, min(20, int(event.filename or 4)))
                    except (TypeError, ValueError):
                        pass
                    async with sf() as session:
                        for _ in range(count):
                            tr = await generator.get_next_track(session)
                            if tr and tr.filepath:
                                await add_to_queue(tr.filepath, is_scheduled=True)
                    logger.info(f"Scheduler generated {count} tracks via PlaylistGeneratorPro")

            elif event.action in ("enable_autodj", "disable_autodj"):
                from app.redis_client import get_redis
                from app.services.redis_queue import autodj_enabled_key
                async_redis = get_redis()
                if async_redis:
                    val = "1" if event.action == "enable_autodj" else "0"
                    await async_redis.set(autodj_enabled_key(1), val)
                    logger.info(f"Scheduler executed {event.action}: auto_dj_enabled={val}")

            elif event.action == "start_relay":
                if event.filename:
                    engine.set_relay_url(event.filename)
                engine.set_relay_mode("GLOBAL")
                logger.info("Scheduler executed start_relay")

            elif event.action == "stop_relay":
                engine.set_relay_mode("NONE")
                logger.info("Scheduler executed stop_relay")

            elif event.action == "play_random_category":
                import random
                from sqlalchemy import select
                from app.database import get_session_sync
                from app.models.models import MusicTrack
                from app.services.redis_queue import add_to_queue

                cat = (getattr(event, "command_params", None) or event.filename or "A").strip()
                async with get_session_sync()() as session:
                    res = await session.execute(
                        select(MusicTrack).where(MusicTrack.category == cat, MusicTrack.disabled == False).limit(50)
                    )
                    tracks = res.scalars().all()
                    if tracks:
                        chosen = random.choice(tracks)
                        await add_to_queue(chosen.filepath, is_scheduled=True)
                        logger.info(f"Scheduler play_random_category({cat}): queued {chosen.title}")

            elif event.action == "scan_library":
                from app.database import get_session_sync
                from app.services.library_scanner import LibraryScanner
                from app.config import settings

                async def _bg_scan():
                    async with get_session_sync()() as session:
                        scanner = LibraryScanner(session)
                        await scanner.scan_directory(settings.audio_dir)

                asyncio.create_task(_bg_scan())
                logger.info("Scheduler triggered scan_library")

            else:
                logger.warning(f"Unknown scheduler action: {event.action}")

        except Exception as e:
            logger.error(f"Error executing event {event.name}: {e}")

        # Handle repeat
        if event.repeat_interval_min and event.repeat_count:
            if event._repeat_remaining is not None:
                event._repeat_remaining -= 1
                if event._repeat_remaining <= 0:
                    event._repeat_remaining = event.repeat_count  # Reset for next cycle


# Per-station scheduler registry
_schedulers: dict[int, RadioScheduler] = {}


def get_scheduler(station_id: int = 1) -> RadioScheduler:
    """Get or create the RadioScheduler instance for a given station_id."""
    if station_id not in _schedulers:
        _schedulers[station_id] = RadioScheduler()
    return _schedulers[station_id]
