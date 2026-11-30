import asyncio
import base64
import logging
from typing import Callable, Optional
import httpx
import numpy as np
import av
from urllib.parse import quote

from app.services.encoder_manager import format_metadata_template

logger = logging.getLogger(__name__)


class IcecastClient:
    """Async Icecast2 / Shoutcast2 streaming client with PyAV encoding and backoff."""

    def __init__(
        self,
        encoder_id: Optional[str] = None,
        on_connected: Optional[Callable[[str], None]] = None,
        on_disconnected: Optional[Callable[[str], int]] = None,
    ):
        self.encoder_id = encoder_id
        self._on_connected = on_connected
        self._on_disconnected = on_disconnected
        self.queue: asyncio.Queue = asyncio.Queue(maxsize=150)
        self.running = False
        self.task: Optional[asyncio.Task] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._local_backoff = 2
        self.settings = {
            "broadcast_enabled": False,
            "icecast_host": "icecast",
            "icecast_port": 8000,
            "icecast_mount": "/live",
            "icecast_password": "hackme",
            "icecast_bitrate": 128,
            "icecast_format": "mp3",
            "metadata_template": "%artist - %title",
            "protocol": "icecast2",
        }

    def update_settings(self, new_settings: dict):
        """Update encoder settings and start/stop streaming accordingly."""
        self.settings.update(new_settings)
        if self.settings.get("broadcast_enabled") and not self.running:
            self.start()
        elif not self.settings.get("broadcast_enabled") and self.running:
            self.stop()

    def start(self):
        """Start the async streaming loop if an event loop is active."""
        if not self.running and self.settings.get("broadcast_enabled"):
            self.running = True
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                self._loop = None
            if self._loop and self._loop.is_running():
                self.task = self._loop.create_task(self._stream_loop())
            else:
                try:
                    self.task = asyncio.create_task(self._stream_loop())
                except RuntimeError:
                    self.task = None
            logger.info(f"Icecast client started (encoder={self.encoder_id or 'default'})")

    def stop(self):
        """Stop the streaming loop cleanly."""
        self.running = False
        if self.task:
            self.task.cancel()
            self.task = None
        logger.info(f"Icecast client stopped (encoder={self.encoder_id or 'default'})")

    def _safe_put(self, chunk: np.ndarray):
        if self.running and not self.queue.full():
            try:
                self.queue.put_nowait(chunk)
            except asyncio.QueueFull:
                pass

    def push_audio_chunk(self, chunk: np.ndarray):
        if not self.running:
            return
        if self._loop and self._loop.is_running():
            try:
                self._loop.call_soon_threadsafe(self._safe_put, chunk)
                return
            except RuntimeError:
                pass
        self._safe_put(chunk)

    async def update_metadata(self, artist: str, title: str, do_not_send_title: bool = False):
        """Push formatted track metadata to the Icecast/Shoutcast server."""
        if not self.settings.get("broadcast_enabled"):
            return

        host = self.settings.get("icecast_host")
        port = self.settings.get("icecast_port")
        mount = self.settings.get("icecast_mount")
        password = self.settings.get("icecast_password")
        station = self.settings.get("icecast_name", "Cloud Radio ALOM")
        template = self.settings.get("metadata_template", "%artist - %title")

        song = format_metadata_template(
            template=template,
            artist=artist,
            title=title,
            station=station,
            do_not_send_title=do_not_send_title,
        )
        url = f"http://{host}:{port}/admin/metadata?mount={mount}&mode=updinfo&song={quote(song)}"

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                await client.get(url, auth=("admin", password))
        except Exception as e:
            logger.error(f"Error updating Icecast metadata (encoder={self.encoder_id or 'default'}): {e}")

    def _next_backoff(self) -> int:
        if self._on_disconnected and self.encoder_id:
            return self._on_disconnected(self.encoder_id)
        val = self._local_backoff
        self._local_backoff = min(60, self._local_backoff * 2)
        return val

    def _notify_connected(self):
        self._local_backoff = 2
        if self._on_connected and self.encoder_id:
            self._on_connected(self.encoder_id)

    async def _stream_loop(self):
        """Main streaming loop with independent exponential backoff reconnection."""
        while self.running:
            host = self.settings.get("icecast_host")
            port = self.settings.get("icecast_port")
            mount = self.settings.get("icecast_mount")
            password = self.settings.get("icecast_password")
            bitrate = int(self.settings.get("icecast_bitrate", 128) or 128)
            fmt = (self.settings.get("icecast_format") or "mp3").lower()

            async def generate_audio():
                import io
                import threading
                output = io.BytesIO()

                if fmt == "aac":
                    container = av.open(output, mode="w", format="adts")
                    stream = container.add_stream("aac", rate=44100)
                elif fmt == "ogg":
                    container = av.open(output, mode="w", format="ogg")
                    stream = container.add_stream("libvorbis", rate=44100)
                else:
                    container = av.open(output, mode="w", format="mp3")
                    stream = container.add_stream("mp3", rate=44100)

                stream.bit_rate = bitrate * 1000
                resampler = av.AudioResampler(
                    format=stream.codec_context.format,
                    layout="stereo",
                    rate=44100,
                )
                enc_lock = threading.Lock()
                enc_closed = False

                def _encode_chunk(chunk_arr: np.ndarray) -> bytes:
                    with enc_lock:
                        if enc_closed:
                            return b""
                        chunk_flt = (chunk_arr.astype(np.float32) / 32768.0).reshape(1, -1)
                        frame = av.AudioFrame.from_ndarray(chunk_flt, format="flt", layout="stereo")
                        frame.sample_rate = 44100
                        for r_frame in resampler.resample(frame):
                            for packet in stream.encode(r_frame):
                                container.mux(packet)
                        encoded = output.getvalue()
                        if encoded:
                            output.seek(0)
                            output.truncate(0)
                        return encoded

                def _flush_and_close() -> bytes:
                    nonlocal enc_closed
                    with enc_lock:
                        if enc_closed:
                            return b""
                        enc_closed = True
                        for packet in stream.encode(None):
                            container.mux(packet)
                        encoded = output.getvalue()
                        container.close()
                        return encoded

                try:
                    while self.running:
                        try:
                            chunk = await asyncio.wait_for(self.queue.get(), timeout=1.0)
                        except asyncio.TimeoutError:
                            continue
                        data = await asyncio.to_thread(_encode_chunk, chunk)
                        if data:
                            yield data
                finally:
                    data = await asyncio.to_thread(_flush_and_close)
                    if data:
                        yield data

            name = self.settings.get("icecast_name", "Cloud Radio ALOM")
            desc = self.settings.get("icecast_description", "Automated Web Radio")
            genre = self.settings.get("icecast_genre", "Various")
            url_site = self.settings.get("icecast_url", "http://localhost:3000")
            is_public = "1" if self.settings.get("icecast_public") else "0"
            content_type = "audio/aac" if fmt == "aac" else ("audio/ogg" if fmt == "ogg" else "audio/mpeg")
            audio_info = f"ice-samplerate=44100;ice-bitrate={bitrate};ice-channels=2"

            writer = None
            try:
                reader, writer = await asyncio.wait_for(
                    asyncio.open_connection(host, int(port)),
                    timeout=10.0,
                )
                auth_b64 = base64.b64encode(f"source:{password}".encode()).decode()
                req = (
                    f"PUT {mount} HTTP/1.0\r\n"
                    f"Authorization: Basic {auth_b64}\r\n"
                    f"User-Agent: Cloud Radio ALOM/2.3\r\n"
                    f"Content-Type: {content_type}\r\n"
                    f"ice-name: {name}\r\n"
                    f"ice-description: {desc}\r\n"
                    f"ice-genre: {genre}\r\n"
                    f"ice-url: {url_site}\r\n"
                    f"ice-public: {is_public}\r\n"
                    f"ice-audio-info: {audio_info}\r\n"
                    "\r\n"
                )
                writer.write(req.encode("utf-8"))
                await writer.drain()

                response = await asyncio.wait_for(reader.read(1024), timeout=10.0)
                if b"200 OK" not in response:
                    logger.error(
                        f"Icecast rejected connection (encoder={self.encoder_id or 'default'}): "
                        f"{response.decode('utf-8', errors='ignore')}"
                    )
                    backoff = self._next_backoff()
                    await asyncio.sleep(backoff)
                    continue

                self._notify_connected()
                async for chunk_bytes in generate_audio():
                    writer.write(chunk_bytes)
                    await writer.drain()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Icecast connection error (encoder={self.encoder_id or 'default'}): {e}")
                backoff = self._next_backoff()
                await asyncio.sleep(backoff)
            finally:
                if writer is not None:
                    try:
                        writer.close()
                        await writer.wait_closed()
                    except Exception:
                        pass
