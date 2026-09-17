import asyncio
import logging
import httpx
import numpy as np
import av
from urllib.parse import quote

logger = logging.getLogger(__name__)

class IcecastClient:
    def __init__(self):
        self.queue = asyncio.Queue(maxsize=150)
        self.running = False
        self.task = None
        self.settings = {
            "broadcast_enabled": False,
            "icecast_host": "icecast",
            "icecast_port": 8000,
            "icecast_mount": "/live",
            "icecast_password": "hackme",
            "icecast_bitrate": 128
        }

    def update_settings(self, new_settings: dict):
        self.settings.update(new_settings)
        if self.settings.get("broadcast_enabled") and not self.running:
            self.start()
        elif not self.settings.get("broadcast_enabled") and self.running:
            self.stop()

    def start(self):
        if not self.running and self.settings.get("broadcast_enabled"):
            self.running = True
            self.task = asyncio.create_task(self._stream_loop())
            logger.info("Icecast client started")

    def stop(self):
        self.running = False
        if self.task:
            self.task.cancel()
            self.task = None
        logger.info("Icecast client stopped")

    def push_audio_chunk(self, chunk: np.ndarray):
        if self.running and not self.queue.full():
            try:
                self.queue.put_nowait(chunk)
            except asyncio.QueueFull:
                pass

    async def update_metadata(self, artist: str, title: str):
        if not self.settings.get("broadcast_enabled"):
            return

        host = self.settings.get("icecast_host")
        port = self.settings.get("icecast_port")
        mount = self.settings.get("icecast_mount")
        password = self.settings.get("icecast_password")
        
        song = f"{artist} - {title}" if artist else title
        url = f"http://{host}:{port}/admin/metadata?mount={mount}&mode=updinfo&song={quote(song)}"
        
        try:
            async with httpx.AsyncClient() as client:
                await client.get(url, auth=("admin", password))
        except Exception as e:
            logger.error(f"Error updating Icecast metadata: {e}")

    async def _stream_loop(self):
        host = self.settings.get("icecast_host")
        port = self.settings.get("icecast_port")
        mount = self.settings.get("icecast_mount")
        password = self.settings.get("icecast_password")
        bitrate = self.settings.get("icecast_bitrate")
        
        url = f"http://{host}:{port}{mount}"
        
        fmt = self.settings.get("icecast_format", "mp3")
        
        async def generate_audio():
            import io
            output = io.BytesIO()
            
            if fmt == "aac":
                container = av.open(output, mode="w", format="adts")
                stream = container.add_stream("aac", rate=44100)
            else:
                container = av.open(output, mode="w", format="mp3")
                stream = container.add_stream("mp3", rate=44100)
                
            stream.bit_rate = bitrate * 1000
            
            resampler = av.AudioResampler(
                format=stream.codec_context.format,
                layout='stereo',
                rate=44100
            )
            
            try:
                while self.running:
                    try:
                        chunk = await asyncio.wait_for(self.queue.get(), timeout=1.0)
                    except asyncio.TimeoutError:
                        continue
                    
                    # Convert int16 chunk to float32 normalized [-1.0, 1.0] for PyAV
                    chunk_flt = chunk.astype(np.float32) / 32768.0
                    
                    # The chunk is already an interleaved 1D array [L1, R1, L2, R2, ...]
                    # Reshape to (1, total_samples) for PyAV packed format
                    chunk_flt = chunk_flt.reshape(1, -1)
                    
                    frame = av.AudioFrame.from_ndarray(chunk_flt, format='flt', layout='stereo')
                    frame.sample_rate = 44100
                    
                    # Resample to the format the encoder explicitly expects (e.g., s32p or fltp)
                    resampled_frames = resampler.resample(frame)
                    
                    for r_frame in resampled_frames:
                        for packet in stream.encode(r_frame):
                            container.mux(packet)
                    
                    data = output.getvalue()
                    if data:
                        yield data
                        output.seek(0)
                        output.truncate(0)
            finally:
                # Flush encoder
                for packet in stream.encode(None):
                    container.mux(packet)
                data = output.getvalue()
                if data:
                    yield data
                container.close()
                    
        name = self.settings.get("icecast_name", "Cloud Radio ALOM")
        desc = self.settings.get("icecast_description", "Automated Web Radio")
        genre = self.settings.get("icecast_genre", "Various")
        url_site = self.settings.get("icecast_url", "http://localhost:3000")
        is_public = "1" if self.settings.get("icecast_public") else "0"
        
        headers = {
            "Content-Type": "audio/aac" if fmt == "aac" else "audio/mpeg",
            "ice-name": name,
            "ice-description": desc,
            "ice-genre": genre,
            "ice-url": url_site,
            "ice-public": is_public,
            "ice-audio-info": f"ice-samplerate=44100;ice-bitrate={bitrate};ice-channels=2"
        }

        try:
            reader, writer = await asyncio.open_connection(host, int(port))
            
            import base64
            auth_b64 = base64.b64encode(f"source:{password}".encode()).decode()
            
            req = (
                f"PUT {mount} HTTP/1.0\r\n"
                f"Authorization: Basic {auth_b64}\r\n"
                f"User-Agent: Cloud Radio ALOM/1.0\r\n"
                f"Content-Type: {headers['Content-Type']}\r\n"
                f"ice-name: {name}\r\n"
                f"ice-description: {desc}\r\n"
                f"ice-genre: {genre}\r\n"
                f"ice-url: {url_site}\r\n"
                f"ice-public: {is_public}\r\n"
                f"ice-audio-info: {headers['ice-audio-info']}\r\n"
                "\r\n"
            )
            
            writer.write(req.encode('utf-8'))
            await writer.drain()
            
            response = await reader.read(1024)
            if b"200 OK" not in response:
                logger.error(f"Icecast rejected connection: {response.decode('utf-8', errors='ignore')}")
                writer.close()
                await writer.wait_closed()
                await asyncio.sleep(5)
                if self.running:
                    self.task = asyncio.create_task(self._stream_loop())
                return
                
            async for chunk_bytes in generate_audio():
                writer.write(chunk_bytes)
                await writer.drain()
                
            writer.close()
            await writer.wait_closed()
            
        except Exception as e:
            logger.error(f"Icecast connection error: {e}")
            await asyncio.sleep(5)
            if self.running:
                self.task = asyncio.create_task(self._stream_loop())
