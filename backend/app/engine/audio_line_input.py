"""
Entrada de Línea de Audio Remota — Conexión PyAV a stream Icecast/HTTP.

Cloud Radio ALOM
───────────────────────────────────────────────────────
Este módulo proporciona la clase `AudioLineInput` que se conecta a un
stream de audio remoto (tipo Icecast, HTTP live stream, etc.) mediante
PyAV, lo decodifica a PCM y alimenta al detector DTMF.

Además, expone un buffer compartido (`relay_buffer`) con los chunks PCM
decodificados en formato Float32 estéreo 44100Hz para que el RadioEngine
pueda consumirlos y pasarlos por el pipeline DSP completo.

Arquitectura:
  - Corre en un hilo separado (`threading.Thread`) para no bloquear
    el Event Loop de FastAPI ni el hilo principal de audio del RadioEngine.
  - Usa `threading.Event` para señalizar parada limpia.
  - Decodifica el stream a PCM S16LE 44100Hz estéreo.
  - Alimenta el `DTMFDetector` con cada chunk decodificado.
  - Deposita cada chunk en `relay_buffer` como Float32 para el mixer.
  - Cuando el detector encuentra un match, lo notifica al `DTMFManager`
    mediante un callback.

Flujo:
  URL remota → PyAV (av.open) → demux → decode → resample → PCM
                                                           ↓
                                                ┌──────────────────┐
                                                │  relay_buffer     │ → RadioEngine (mixer)
                                                │  (Queue, Float32) │
                                                └──────────────────┘
                                                           ↓
                                                DTMFDetector.feed()
                                                           ↓
                                                ¿Match? → callback(event_id, seq)
"""

import threading
import logging
import time
import queue as queue_module
from typing import Optional, Callable, Tuple
from pathlib import Path

import numpy as np
import av

from app.engine.dtmf_detector import DTMFDetector, SAMPLE_RATE, CHUNK_FRAMES

logger = logging.getLogger(__name__)

# Constantes de audio (coinciden con radio_engine.py)
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit = 2 bytes
FRAME_SIZE = SAMPLE_WIDTH * CHANNELS  # 4 bytes por frame (stéreo 16-bit)
CHUNK_SIZE = CHUNK_FRAMES * FRAME_SIZE  # bytes por chunk (~4096 bytes)

# Tamaño máximo del relay buffer en chunks.
# 200 chunks × ~23ms = ~4.6 segundos de buffer máximo.
# Esto evita fugas de memoria si el mixer se atrasa temporalmente.
RELAY_BUFFER_MAXSIZE = 200


class AudioLineInput:
    """
    Conexión a un stream de audio remoto para detección DTMF y relay.

    Gestiona un hilo worker que se conecta a una URL de stream (Icecast/HTTP),
    decodifica el audio en tiempo real y:
      1. Alimenta al DTMFDetector para detección de tonos.
      2. Deposita los chunks PCM (Float32 estéreo) en `relay_buffer`
         para que el RadioEngine los mezcle en el pipeline de salida.

    Args:
        detector: Instancia de DTMFDetector a alimentar
        on_match: Callback opcional cuando se detecta un match de secuencia
                  Recibe (event_id, sequence)
        reconnect_delay: Segundos de espera antes de reconectar tras error
    """

    def __init__(
        self,
        detector: DTMFDetector,
        on_match: Optional[Callable[[str, str], None]] = None,
        reconnect_delay: float = 5.0,
        control_queue: Optional[queue_module.Queue] = None,
        mode: str = "GLOBAL",
        max_retries: Optional[int] = None,
    ):
        self.detector = detector
        self._on_match = on_match
        self._reconnect_delay = reconnect_delay
        self.control_queue = control_queue
        self.mode = mode
        self.max_retries = max_retries if max_retries is not None else (2 if mode == "EVENT" else float('inf'))
        self.retry_count = 0
        self.simulate_drop = False

        # ─── Relay Buffer (thread-safe) ──────────────────────────────────
        # Buffer circular de chunks PCM en Float32 estéreo 44100Hz.
        # El RadioEngine consume de aquí cuando relay_mode está activo.
        # maxsize evita crecimiento infinito por lags del mixer.
        self.relay_buffer: queue_module.Queue = queue_module.Queue(
            maxsize=RELAY_BUFFER_MAXSIZE
        )

        # Estado del hilo
        self._url: Optional[str] = None
        self._thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._running = False
        self._connected = False

        # Estadísticas
        self._bytes_read: int = 0
        self._chunks_processed: int = 0
        self._reconnect_count: int = 0
        self._relay_chunks_dropped: int = 0  # chunks descartados por cola llena

    # ─── Propiedades ─────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """Indica si el hilo worker está activo."""
        return self._running and self._thread is not None and self._thread.is_alive()

    @property
    def is_connected(self) -> bool:
        """Indica si hay una conexión activa al stream remoto."""
        return self._connected

    @property
    def url(self) -> Optional[str]:
        """URL del stream remoto actual."""
        return self._url

    @property
    def relay_buffer_size(self) -> int:
        """Número de chunks actualmente en el relay buffer."""
        return self.relay_buffer.qsize()

    @property
    def relay_chunks_dropped(self) -> int:
        """Chunks descartados por cola llena (estadística)."""
        return self._relay_chunks_dropped

    # ─── Control de Ciclo de Vida ────────────────────────────────────────

    def start(self, url: str):
        """
        Inicia la conexión al stream remoto en un hilo separado.

        Si ya hay una conexión activa, la detiene y reinicia con la nueva URL.

        Args:
            url: URL del stream remoto (ej. "http://nacional.stream:8000/live")
        """
        if self.is_running:
            logger.info(f"Reconectando desde '{self._url}' a '{url}'")
            self.stop()

        self._url = url
        self._stop_event.clear()
        self._running = True
        self._relay_chunks_dropped = 0

        self._thread = threading.Thread(
            target=self._worker_loop,
            daemon=True,
            name="audio-line-input",
        )
        self._thread.start()
        logger.info(f"AudioLineInput iniciado: {url}")

    def stop(self):
        """
        Detiene la conexión al stream remoto de forma limpia.

        Señaliza el evento de parada y espera hasta 3 segundos
        a que el hilo termine.
        """
        self._running = False
        self._stop_event.set()
        self._connected = False

        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3.0)
            if self._thread.is_alive():
                logger.warning("AudioLineInput: hilo no terminó a tiempo")
            self._thread = None

        # Limpiar buffer residual
        self.reset_relay_buffer()

        logger.info("AudioLineInput detenido")

    def set_url(self, url: str):
        """
        Cambia la URL del stream remoto en caliente.

        Args:
            url: Nueva URL del stream
        """
        if url == self._url and self.is_running:
            logger.debug(f"Misma URL, ignorando")
            return
        self.start(url)

    # ─── Relay Buffer API ────────────────────────────────────────────────

    def get_relay_chunk(self, timeout: float = 0.005) -> Optional[np.ndarray]:
        """
        Obtiene un chunk PCM del relay buffer (no bloqueante).

        Este método es llamado por el RadioEngine desde su hilo de streaming
        para obtener el audio del stream remoto cuando relay_mode está activo.

        Args:
            timeout: Tiempo máximo de espera en segundos (default: 5ms)

        Returns:
            Array numpy Float32 estéreo 44100Hz de forma (CHUNK_FRAMES, CHANNELS),
            o None si no hay datos disponibles en el timeout.
        """
        try:
            return self.relay_buffer.get(timeout=timeout)
        except queue_module.Empty:
            return None

    def reset_relay_buffer(self):
        """
        Vacía el relay buffer por completo.

        Útil al reconectar al stream o al cambiar de URL para evitar
        reproducir chunks del stream anterior.
        """
        dropped = 0
        while not self.relay_buffer.empty():
            try:
                self.relay_buffer.get_nowait()
                dropped += 1
            except queue_module.Empty:
                break
        if dropped > 0:
            logger.debug(f"Relay buffer limpiado: {dropped} chunks descartados")

    def _put_relay_chunk(self, chunk: np.ndarray):
        """
        Deposita un chunk PCM en el relay buffer.

        Convierte el chunk a Float32 estéreo (formato interno del motor)
        y lo pone en la cola. Si la cola está llena, descarta el chunk
        más viejo para evitar bloquear el hilo worker.

        Args:
            chunk: Array numpy con samples PCM (int16 interleaved o float32)
        """
        if self.simulate_drop:
            return  # Simulando buffer underrun de red

        # Asegurar formato Float32 estéreo (CHUNK_FRAMES, CHANNELS)
        float_chunk = self._to_float32_stereo(chunk)

        try:
            self.relay_buffer.put(float_chunk, block=False)
        except queue_module.Full:
            # La cola está llena — el mixer está atrasado.
            # Descartamos el chunk más viejo para mantener latencia baja.
            try:
                self.relay_buffer.get_nowait()
                self._relay_chunks_dropped += 1
                self.relay_buffer.put(float_chunk, block=False)
            except (queue_module.Empty, queue_module.Full):
                pass

    @staticmethod
    def _to_float32_stereo(chunk: np.ndarray) -> np.ndarray:
        """
        Convierte un chunk PCM al formato interno del motor: Float32 estéreo.

        El formato de salida es un array numpy de forma (CHUNK_FRAMES, CHANNELS)
        con valores Float32 en rango [-1.0, 1.0].

        Args:
            chunk: Array numpy de audio en cualquier formato soportado
                   (int16 interleaved, float32 mono, etc.)

        Returns:
            Array numpy Float32 de forma (CHUNK_FRAMES, CHANNELS)
        """
        # Convertir a float32
        if chunk.dtype == np.int16:
            samples = chunk.astype(np.float32) / 32768.0
        elif chunk.dtype == np.int32:
            samples = chunk.astype(np.float32) / 2147483648.0
        elif chunk.dtype == np.float64:
            samples = chunk.astype(np.float32)
        elif chunk.dtype == np.float32:
            samples = chunk
        else:
            try:
                samples = chunk.astype(np.float32)
            except Exception:
                logger.warning(f"Tipo no soportado para relay: {chunk.dtype}")
                return np.zeros((CHUNK_FRAMES, CHANNELS), dtype=np.float32)

        # Si está en rango int16 sin escalar, normalizar
        if np.max(np.abs(samples)) > 1.0:
            samples /= 32768.0

        # Asegurar forma (CHUNK_FRAMES, CHANNELS)
        if samples.ndim == 1:
            # Interleaved: L,R,L,R,...
            expected = CHUNK_FRAMES * CHANNELS
            if len(samples) >= expected:
                samples = samples[:expected]
            else:
                # Rellenar con ceros si es muy corto
                pad = np.zeros(expected - len(samples), dtype=np.float32)
                samples = np.concatenate([samples, pad])
            samples = samples.reshape(CHUNK_FRAMES, CHANNELS)
        elif samples.ndim == 2 and samples.shape[1] != CHANNELS:
            # Mono u otro número de canales → duplicar/mezclar a estéreo
            if samples.shape[1] == 1:
                samples = np.repeat(samples, CHANNELS, axis=1)
            else:
                # Promediar todos los canales y duplicar
                mono = samples.mean(axis=1, keepdims=True)
                samples = np.repeat(mono, CHANNELS, axis=1)

        # Recortar al tamaño exacto del chunk
        if samples.shape[0] > CHUNK_FRAMES:
            samples = samples[:CHUNK_FRAMES, :]
        elif samples.shape[0] < CHUNK_FRAMES:
            pad = np.zeros((CHUNK_FRAMES - samples.shape[0], CHANNELS), dtype=np.float32)
            samples = np.vstack([samples, pad])

        return samples

    # ─── Callback de Match ───────────────────────────────────────────────

    def set_on_match(self, callback: Callable[[str, str], None]):
        """
        Establece el callback para cuando se detecte un match DTMF.

        Args:
            callback: Función que recibe (event_id, sequence)
        """
        self._on_match = callback

    # ─── Worker Thread ───────────────────────────────────────────────────

    def _worker_loop(self):
        """
        Bucle principal del hilo worker.

        Conecta al stream remoto, decodifica audio y:
          1. Alimenta al DTMFDetector.
          2. Deposita chunks en relay_buffer para el mixer.
        En caso de error, espera y reintenta la conexión automáticamente.
        """
        logger.info(f"Hilo AudioLineInput iniciado para: {self._url}")

        while self._running and not self._stop_event.is_set() and self.retry_count <= self.max_retries:
            try:
                if self.control_queue:
                    self.control_queue.put({"type": "RELAY_STATUS", "status": "CONNECTING", "mode": self.mode})
                self._connect_and_process()
            except Exception as e:
                logger.error(f"Error en AudioLineInput: {e}")
                self._connected = False

                self.retry_count += 1
                if self.mode == "EVENT" and self.retry_count > self.max_retries:
                    if self.control_queue:
                        self.control_queue.put({"type": "RELAY_STATUS", "status": "FAILED", "mode": self.mode})
                    break

                if self.control_queue:
                    self.control_queue.put({"type": "RELAY_STATUS", "status": "RECONNECTING", "mode": self.mode})

                # Esperar antes de reconectar
                if self._running and not self._stop_event.is_set():
                    self._reconnect_count += 1
                    logger.info(
                        f"Reconexión en {self._reconnect_delay}s "
                        f"(intento #{self._reconnect_count}/{self.max_retries})"
                    )
                    self._stop_event.wait(self._reconnect_delay)

        logger.info("Hilo AudioLineInput terminado")

    def _connect_and_process(self):
        """
        Conecta al stream remoto con PyAV y procesa el audio.

        Usa `av.open(url)` para conectarse al stream. Luego itera sobre
        los paquetes de audio, los decodifica, resamplea a 44100Hz S16LE
        estéreo, y:
          1. Alimenta al DTMFDetector.
          2. Deposita cada chunk en relay_buffer como Float32.

        PyAV maneja internamente:
          - Buffering de red
          - Reordenamiento de paquetes
          - Decodificación de codecs (MP3, AAC, etc.)
        """
        container = None
        file_obj = None

        try:
            from app.services.metadata_dispatcher import validate_webhook_url
            if not validate_webhook_url(self._url):
                raise ValueError(f"Blocked unsafe relay URL: {self._url}")

            # Abrir el stream remoto
            logger.info(f"Conectando a stream remoto: {self._url}")

            import urllib.request
            req = urllib.request.Request(
                self._url,
                headers={
                    "User-Agent": "CloudRadioALOM/1.0",
                    "Icy-MetaData": "0",  # No metadata Icecast
                }
            )
            file_obj = urllib.request.urlopen(req, timeout=30)
            container = av.open(file_obj)

            # Encontrar el primer stream de audio
            audio_stream = None
            audio_stream_idx = None
            for idx, stream in enumerate(container.streams):
                if stream.type == "audio":
                    audio_stream = stream
                    audio_stream_idx = idx
                    break

            if audio_stream is None:
                raise ValueError("No se encontró stream de audio en la URL remota")

            logger.info(
                f"Stream remoto conectado: {self._url} "
                f"(codec={audio_stream.codec_context.name}, "
                f"sample_rate={audio_stream.codec_context.sample_rate}Hz, "
                f"channels={audio_stream.codec_context.channels})"
            )

            # Crear resampler para formato consistente (S16, 44100Hz, stereo)
            resampler = av.audio.resampler.AudioResampler(
                format="s16",
                layout="stereo",
                rate=SAMPLE_RATE,
            )

            self._connected = True
            self.retry_count = 0
            if self.control_queue:
                self.control_queue.put({"type": "RELAY_STATUS", "status": "ACTIVE", "mode": self.mode})
            self._bytes_read = 0
            self._chunks_processed = 0

            # Limpiar buffer residual de una conexión anterior
            self.reset_relay_buffer()

            # Búfer de samples acumulados para formar chunks completos
            sample_buffer = np.array([], dtype=np.int16)

            # Iterar sobre paquetes del stream
            for packet in container.demux(audio_stream):
                # Verificar señal de parada
                if self._stop_event.is_set():
                    logger.info("Parada solicitada durante procesamiento de stream")
                    break

                # Decodificar el paquete
                try:
                    frames = audio_stream.codec_context.decode(packet)
                except Exception as e:
                    logger.warning(f"Error decodificando paquete: {e}")
                    continue

                for frame in frames:
                    # Resamplear a nuestro formato objetivo
                    resampled_frames = resampler.resample(frame)

                    for resampled in resampled_frames:
                        # Convertir a numpy array
                        arr = resampled.to_ndarray()  # shape: (channels, nb_samples)

                        # Transponer de (channels, samples) a (samples, channels)
                        arr = arr.transpose()

                        # Aplanar a interleaved: L R L R L R ...
                        flat = arr.flatten()

                        # Acumular en el búfer
                        sample_buffer = np.concatenate([sample_buffer, flat])
                        self._bytes_read += len(flat) * 2  # 2 bytes per sample (int16)

                        # Procesar chunks completos
                        samples_per_chunk = CHUNK_FRAMES * CHANNELS
                        while len(sample_buffer) >= samples_per_chunk:
                            chunk = sample_buffer[:samples_per_chunk]
                            sample_buffer = sample_buffer[samples_per_chunk:]

                            # 1. Alimentar al detector DTMF
                            self._process_chunk(chunk)

                            # 2. Depositar en relay buffer (como Float32 estéreo)
                            self._put_relay_chunk(chunk)

            # ─── Fin del stream ───────────────────────────────────────────
            logger.info(f"Stream remoto finalizado: {self._url}")

        except Exception as e:
            logger.error(f"Error en conexión a stream remoto '{self._url}': {e}")
            raise

        finally:
            self._connected = False
            # Limpiar recursos
            if container:
                try:
                    container.close()
                except Exception:
                    pass
            if file_obj:
                try:
                    file_obj.close()
                except Exception:
                    pass

    def _process_chunk(self, chunk: np.ndarray):
        """
        Procesa un chunk de audio PCM a través del detector DTMF.

        Args:
            chunk: Array numpy int16 con samples PCM interleaved
        """
        self._chunks_processed += 1

        # Alimentar al detector
        digit = self.detector.feed(chunk)

        # Si se detectó un dígito, verificar secuencias registradas
        if digit is not None:
            # El detector ya agregó el dígito a su búfer interno
            # El DTMFManager se encarga de llamar a check_sequences()
            # periódicamente o podemos hacerlo aquí mismo
            pass

    # ─── Utilidades ──────────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Retorna estadísticas de la conexión."""
        return {
            "url": self._url,
            "running": self.is_running,
            "connected": self._connected,
            "bytes_read": self._bytes_read,
            "chunks_processed": self._chunks_processed,
            "reconnects": self._reconnect_count,
            "relay_buffer_size": self.relay_buffer_size,
            "relay_chunks_dropped": self._relay_chunks_dropped,
        }
