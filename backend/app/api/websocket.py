"""WebSocket handler for real-time status broadcasting at 10Hz."""

import asyncio
import json
import logging
import time
from typing import Optional, Set
from fastapi import WebSocket, WebSocketDisconnect

from app.engine.radio_engine import get_engine, RadioEngine
from app.models.schemas import TrackStatus
from app.config import settings
from app.database import get_session
from app.services.queue_persistence import save_queue_to_db
from app.services.redis_queue import add_to_queue, remove_from_queue, reorder_queue

logger = logging.getLogger(__name__)


class ConnectionManager:
    """Manages WebSocket connections and broadcasts status per station."""

    def __init__(self):
        self._connections: dict[int, Set[WebSocket]] = {}
        self._broadcast_tasks: dict[int, asyncio.Task] = {}

    async def connect(self, websocket: WebSocket, station_id: int = 1):
        """Accept a new WebSocket connection for a given station."""
        await websocket.accept()
        conns = self._connections.setdefault(station_id, set())
        conns.add(websocket)
        logger.info(f"WebSocket connected (station={station_id}). Total: {len(conns)}")

        task = self._broadcast_tasks.get(station_id)
        if task is None or task.done():
            self._broadcast_tasks[station_id] = asyncio.create_task(
                self._broadcast_loop(station_id)
            )

    async def disconnect(self, websocket: WebSocket, station_id: int = 1):
        """Remove a WebSocket connection."""
        conns = self._connections.get(station_id)
        if conns:
            conns.discard(websocket)
            logger.info(f"WebSocket disconnected (station={station_id}). Total: {len(conns)}")
            if len(conns) == 0:
                task = self._broadcast_tasks.pop(station_id, None)
                if task and not task.done():
                    task.cancel()

    async def broadcast(self, status: TrackStatus, station_id: int = 1):
        """Send status to all connected clients for station_id."""
        if not self._connections.get(station_id):
            return
        await self._broadcast_payload(status.model_dump_json(), station_id=station_id)

    async def _broadcast_payload(self, payload: str, station_id: int = 1):
        """Send a serialized JSON payload to all connected WebSocket clients for station_id."""
        conns_set = self._connections.get(station_id)
        if not conns_set:
            return
        conns = list(conns_set)

        async def _send_one(ws: WebSocket):
            await asyncio.wait_for(ws.send_text(payload), timeout=1.0)

        results = await asyncio.gather(
            *(_send_one(ws) for ws in conns),
            return_exceptions=True,
        )
        for ws, res in zip(conns, results):
            if isinstance(res, Exception):
                conns_set.discard(ws)

    async def _broadcast_loop(self, station_id: int = 1):
        """Listen to Redis Pub/Sub for station_id and broadcast engine status at 10Hz."""
        from app.redis_client import get_redis
        from app.services.redis_queue import status_channel

        redis_client = get_redis()
        if not redis_client:
            logger.error("Redis client not initialized for broadcast loop")
            return

        channel = status_channel(station_id)
        pubsub = redis_client.pubsub()
        await pubsub.subscribe(channel)
        logger.info(f"Subscribed to {channel} channel in Redis")

        try:
            async for message in pubsub.listen():
                if not self._connections.get(station_id):
                    break
                if message["type"] == "message":
                    if self._connections.get(station_id):
                        await self._broadcast_payload(message["data"], station_id=station_id)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Redis Pub/Sub broadcast error ({channel}): {e}")
        finally:
            try:
                await pubsub.unsubscribe(channel)
            finally:
                await pubsub.aclose()
            logger.info(f"Unsubscribed from {channel} channel")


# Singleton connection manager
manager = ConnectionManager()


async def websocket_endpoint(websocket: WebSocket, token: str | None = None):
    """
    WebSocket endpoint at /ws/status.
    Sends TrackStatus JSON at 10Hz for the requested ?station_id= (default 1).
    """
    token = token or websocket.query_params.get("token")
    try:
        station_id = int(websocket.query_params.get("station_id", "1"))
    except ValueError:
        await websocket.close(code=4000, reason="Invalid station_id")
        return

    if not token:
        await websocket.close(code=4001, reason="Authentication required")
        return

    current_user = None
    allowed_station = False
    try:
        from app.auth.deps import validate_ws_token, user_has_station_access
        from app.database import get_session_sync
        async with get_session_sync()() as session:
            current_user = await validate_ws_token(token, session)
            if current_user is not None:
                allowed_station = await user_has_station_access(current_user, station_id, session)
    except Exception as e:
        logger.error(f"WebSocket auth error: {e}")

    if current_user is None:
        await websocket.close(code=4001, reason="Invalid or expired token")
        return
    if not allowed_station:
        await websocket.close(code=4003, reason=f"Access denied to station {station_id}")
        return
    
    await manager.connect(websocket, station_id=station_id)
    try:
        while True:
            # Wait for incoming messages (control commands from client)
            data = await websocket.receive_text()
            try:
                msg = json.loads(data)
                await _handle_ws_message(websocket, msg, current_user, station_id=station_id)
            except json.JSONDecodeError:
                await websocket.send_json({"error": "Invalid JSON"})
    except WebSocketDisconnect:
        pass
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        await manager.disconnect(websocket, station_id=station_id)


async def _persist_queue(engine):
    """Save queue to database (async helper)."""
    try:
        from app.database import get_session_sync
        async with get_session_sync()() as session:
            await save_queue_to_db(session, engine)
            await session.commit()
    except Exception as e:
        logger.warning(f"Could not persist queue: {e}")


WS_ACTION_PERMISSIONS = {
    "play": "playback_control",
    "pause": "playback_control",
    "stop": "playback_control",
    "next": "playback_control",
    "prev": "playback_control",
    "jump_to_queue": "playback_control",
    "seek": "playback_control",
    "set_volume": "playback_control",
    "add_to_queue": "edit_queue",
    "remove_from_queue": "edit_queue",
    "reorder_queue": "edit_queue",
    "cart_play": "manage_cartwall",
    "cart_stop": "manage_cartwall",
    "set_relay": "edit_settings",
    "simulate_relay_drop": "edit_settings",
    "mic_on": "use_mic",
    "mic_off": "use_mic",
}


async def _handle_ws_message(websocket: WebSocket, msg: dict, current_user=None, station_id: int = 1):
    """Handle incoming WebSocket control messages."""
    action = msg.get("action")
    required_perm = WS_ACTION_PERMISSIONS.get(action)
    if required_perm is not None:
        from app.auth.deps import user_has_permission
        if not user_has_permission(current_user, required_perm):
            await websocket.send_json({"error": f"Missing required permission: {required_perm}"})
            return

    engine = get_engine(station_id)

    if action == "play":
        await engine.async_hydrate_index_cue_points()
        engine.play()
        await websocket.send_json({"status": "ok", "action": "play"})
    elif action == "pause":
        engine.pause()
        await websocket.send_json({"status": "ok", "action": "pause"})
    elif action == "stop":
        fade = msg.get("fade_out_ms", 0)
        engine.stop(fade_out_ms=fade)
        await websocket.send_json({"status": "ok", "action": "stop"})
    elif action == "next":
        fade = msg.get("fade_out_ms", 0)
        await engine.async_hydrate_index_cue_points(engine._current_index + 1)
        engine.next(fade_out_ms=fade)
        await websocket.send_json({"status": "ok", "action": "next"})
    elif action == "prev":
        await engine.async_hydrate_index_cue_points(max(0, engine._current_index - 1))
        engine.prev()
        await websocket.send_json({"status": "ok", "action": "prev"})
    elif action == "jump_to_queue":
        index = msg.get("index", -1)
        if index < 0:
            await websocket.send_json({"error": "Invalid index"})
            return
        await engine.async_hydrate_index_cue_points(index)
        success = engine.play_index(index)
        await websocket.send_json({"status": "ok" if success else "failed", "action": "jump_to_queue"})
    elif action == "seek":
        position = msg.get("position", -1)
        if position < 0:
            await websocket.send_json({"error": "Invalid position"})
            return
        success = engine.seek(position)
        await websocket.send_json({"status": "ok" if success else "failed", "action": "seek", "position": position})
    elif action == "set_volume":
        volume = msg.get("volume", 0.8)
        engine.set_volume(volume)
        # Persist to database
        try:
            from app.api.settings import _set_setting
            async for session in get_session():
                await _set_setting(session, "volume", str(volume), "Playback volume level (0.0 to 1.0)")
                await session.commit()
                break
        except Exception as e:
            logger.warning(f"Could not persist volume to database: {e}")
        await websocket.send_json({"status": "ok", "action": "set_volume", "volume": volume})
    elif action == "add_to_queue":
        filename = msg.get("filename", "")
        if not filename:
            await websocket.send_json({"error": "Missing filename"})
            return
        try:
            await add_to_queue(filename)
            await websocket.send_json({"status": "ok", "action": "add_to_queue", "filename": filename})
        except FileNotFoundError as e:
            await websocket.send_json({"error": str(e)})
        except Exception as e:
            logger.error(f"add_to_queue error: {e}")
            await websocket.send_json({"error": str(e)})
    elif action == "remove_from_queue":
        index = msg.get("index", -1)
        if index < 0:
            await websocket.send_json({"error": "Invalid index"})
            return
        local_len = len(engine._queue)
        if index < local_len:
            success = engine.remove_from_queue(index)
        else:
            success = await remove_from_queue(index - local_len)
        await websocket.send_json({"status": "ok" if success else "failed", "action": "remove_from_queue"})
    elif action == "reorder_queue":
        from_index = msg.get("from_index", -1)
        to_index = msg.get("to_index", -1)
        if from_index < 0 or to_index < 0:
            await websocket.send_json({"error": "Invalid indices"})
            return
            
        local_len = len(engine._queue)
        if from_index >= local_len and to_index >= local_len:
            success = await reorder_queue(from_index - local_len, to_index - local_len)
        elif from_index < local_len and to_index < local_len:
            success = engine.reorder_queue(from_index, to_index)
        else:
            from app.services.redis_queue import cross_boundary_reorder
            success = await cross_boundary_reorder(engine, from_index, to_index)
            
        await websocket.send_json({"status": "ok" if success else "failed", "action": "reorder_queue"})
    elif action == "cart_play":
        filename = msg.get("filename", "")
        if not filename:
            await websocket.send_json({"error": "Missing filename"})
            return
        # Handle "stopall" special command
        if filename == "stopall":
            engine.stop_all_carts()
            await websocket.send_json({"status": "ok", "action": "cart_stop_all"})
            return
        success = engine.play_cart(filename)
        await websocket.send_json({"status": "ok" if success else "failed", "action": "cart_play"})
    elif action == "cart_stop":
        engine.stop_all_carts()
        await websocket.send_json({"status": "ok", "action": "cart_stop"})
    elif action == "set_relay":
        # New endpoint for configuring Relay mode and URL
        url = msg.get("url", "")
        mode = msg.get("mode", "NONE")
        if mode != "NONE" and not url:
            await websocket.send_json({"error": "Missing url for relay"})
            return
        if mode != "NONE":
            from app.services.metadata_dispatcher import validate_webhook_url
            if not validate_webhook_url(url):
                await websocket.send_json({"error": "Invalid or unsafe relay URL"})
                return
            engine.set_relay_url(url)
        engine.set_relay_mode(mode)
        await websocket.send_json({"status": "ok", "action": "set_relay", "mode": mode})
    elif action == "simulate_relay_drop":
        # Chaos engineering endpoint
        drop = msg.get("drop", True)
        if engine._relay_line_input:
            engine._relay_line_input.simulate_drop = drop
            if drop:
                engine._relay_line_input.reset_relay_buffer()
            await websocket.send_json({"status": "ok", "action": "simulate_relay_drop", "drop": drop})
        else:
            await websocket.send_json({"error": "Relay not active"})
    elif action == "mic_on":
        # Check permission: user must have use_mic or full_access
        if current_user is not None:
            from app.auth.deps import user_has_permission
            if not user_has_permission(current_user, "use_mic"):
                logger.warning(
                    f"User {current_user.username} (ID={current_user.id}) denied mic_on: missing use_mic"
                )
                await websocket.send_json({"error": "Missing required permission: use_mic"})
                return
        if not getattr(engine, "_mic_enabled", True):
            await websocket.send_json({"error": "Microphone module is disabled in studio settings"})
            return
        engine.mic_on()
        await websocket.send_json({"status": "ok", "action": "mic_on", "mic_active": True})
    elif action == "mic_off":
        # Check permission: user must have use_mic or full_access
        if current_user is not None:
            from app.auth.deps import user_has_permission
            if not user_has_permission(current_user, "use_mic"):
                logger.warning(
                    f"User {current_user.username} (ID={current_user.id}) denied mic_off: missing use_mic"
                )
                await websocket.send_json({"error": "Missing required permission: use_mic"})
                return
        engine.mic_off()
        await websocket.send_json({"status": "ok", "action": "mic_off", "mic_active": False})
    elif action == "ping":
        await websocket.send_json({"status": "pong", "timestamp": time.time()})
    else:
        await websocket.send_json({"error": f"Unknown action: {action}"})


async def mic_websocket_endpoint(websocket: WebSocket, token: str | None = None):
    """
    WebSocket endpoint at /ws/mic for receiving browser microphone audio.

    The browser sends raw PCM 16-bit mono 44100Hz audio chunks as binary messages.
    The server buffers these chunks and mixes them into the main audio output.

    Requires a valid JWT token with 'use_mic' permission.
    """
    token = token or websocket.query_params.get("token")
    # MIC is a sensitive function - always require authentication
    logger.info(f"MIC endpoint hit! Token presence: {bool(token)}")
    if not token:
        await websocket.close(code=4001, reason="Authentication required for mic access")
        return
    
    # Validate JWT token and check use_mic permission
    from app.auth.jwt import decode_token
    from app.auth.deps import validate_ws_token, user_has_permission
    
    payload = decode_token(token)
    logger.info(f"MIC endpoint token decoded: {payload is not None}")
    if payload is None:
        await websocket.close(code=4001, reason="Invalid or expired token")
        return
    
    # Get user from DB
    current_user = None
    try:
        async for session in get_session():
            current_user = await validate_ws_token(token, session)
            break
    except Exception as e:
        logger.error(f"MIC endpoint error getting user: {e}")
        pass
    
    logger.info(f"MIC endpoint user found: {current_user is not None}")
    if current_user is None:
        await websocket.close(code=4001, reason="User not found")
        return
    
    # Check use_mic permission
    if not user_has_permission(current_user, "use_mic"):
        logger.warning(
            f"User {current_user.username} (ID={current_user.id}) denied mic WebSocket: missing use_mic"
        )
        await websocket.close(code=4003, reason="Missing required permission: use_mic")
        return

    await websocket.accept()
    try:
        mic_station_id = int(websocket.query_params.get("station_id", "1"))
    except ValueError:
        mic_station_id = 1
    engine = get_engine(mic_station_id)
    logger.info(f"MIC WebSocket connected (station={mic_station_id})")

    try:
        while True:
            # Receive binary PCM audio data from browser
            data = await websocket.receive_bytes()
            if engine.is_mic_active():
                engine.push_mic_audio(data)
    except WebSocketDisconnect:
        logger.info("MIC WebSocket disconnected")
    except Exception as e:
        logger.error(f"MIC WebSocket error: {e}")
    finally:
        # If mic is active when websocket disconnects, turn it off
        if engine.is_mic_active():
            engine.mic_off()
            logger.info("MIC turned off due to WebSocket disconnect")


async def audio_websocket_endpoint(websocket: WebSocket, token: str | None = None):
    """
    WebSocket endpoint at /ws/audio for streaming PCM audio to the browser.

    Requires a valid JWT access token passed as query parameter.
    """
    token = token or websocket.query_params.get("token")
    if not token:
        await websocket.close(code=4001, reason="Authentication required")
        return

    current_user = None
    try:
        from app.auth.deps import validate_ws_token
        from app.database import get_session_sync
        async with get_session_sync()() as session:
            current_user = await validate_ws_token(token, session)
    except Exception as e:
        logger.error(f"Audio WebSocket auth error: {e}")

    if current_user is None:
        await websocket.close(code=4001, reason="Invalid or expired token")
        return

    await websocket.accept()
    try:
        audio_station_id = int(websocket.query_params.get("station_id", "1"))
    except ValueError:
        audio_station_id = 1
    engine = get_engine(audio_station_id)
    logger.info(f"Audio WebSocket connected (station={audio_station_id})")

    # Capture the asyncio event loop from this async context
    # This is critical: send_pcm runs from a non-asyncio thread (audio streaming thread),
    # so it needs the correct loop to schedule coroutines.
    loop = asyncio.get_running_loop()
    send_queue: asyncio.Queue = asyncio.Queue(maxsize=6)

    def _enqueue_from_thread(item):
        if send_queue.full():
            try:
                send_queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            send_queue.put_nowait(item)
        except asyncio.QueueFull:
            pass

    def send_pcm(data: bytes, is_cmd: bool = False):
        """Non-blocking callback to enqueue PCM data or JSON commands for this client."""
        try:
            if websocket.client_state.name == "CONNECTED":
                loop.call_soon_threadsafe(_enqueue_from_thread, (is_cmd, data))
        except Exception as e:
            logger.warning(f"Audio WebSocket enqueue error: {e}")

    async def _sender_loop():
        try:
            while True:
                is_cmd, data = await send_queue.get()
                if is_cmd:
                    await asyncio.wait_for(websocket.send_text(data.decode("utf-8")), timeout=2.0)
                else:
                    await asyncio.wait_for(websocket.send_bytes(data), timeout=2.0)
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.debug(f"Audio WebSocket sender stopped: {e}")

    # Register this client's callback
    engine.on_audio_data(send_pcm)
    sender_task = asyncio.create_task(_sender_loop())

    try:
        # Send audio format info as first message (JSON)
        await websocket.send_json({
            "type": "audio_format",
            "format": "S16LE",
            "channels": 2,
            "sample_rate": 44100,
            "sample_size": 16,
        })

        # Keep connection alive - listen for any incoming messages
        while True:
            try:
                data = await websocket.receive_text()
                msg = json.loads(data)
                if msg.get("action") == "ping":
                    await websocket.send_json({"status": "pong"})
            except json.JSONDecodeError:
                pass
    except WebSocketDisconnect:
        logger.info("Audio WebSocket disconnected")
    except Exception as e:
        logger.error(f"Audio WebSocket error: {e}")
    finally:
        sender_task.cancel()
        try:
            await sender_task
        except asyncio.CancelledError:
            pass
        # Remove this client's callback
        engine.remove_audio_callback(send_pcm)
        logger.info("Audio WebSocket cleaned up")
