"""
Orquestador DTMF — Puente entre AudioLineInput, DTMFDetector y Redis Pub/Sub.

Cloud Radio ALOM
───────────────────────────────────────────────────────
Este módulo proporciona la clase `DTMFManager` que actúa como orquestador
central para el sistema de detección de tonos DTMF.

Responsabilidades:
  1. Gestionar el ciclo de vida del AudioLineInput (conexión al stream remoto)
  2. Mantener el registro de secuencias DTMF esperadas (event_id → secuencia)
  3. Verificar periódicamente si el búfer del detector coincide con alguna
     secuencia registrada
  4. Publicar los matches en Redis Pub/Sub (canal `dtmf:match`) para que
     el Scheduler los recoja
  5. Escuchar en Redis Pub/Sub los canales de registro/baja de secuencias
     (`dtmf:register`, `dtmf:unregister`)

Flujo:
  Scheduler → Redis PUBLISH dtmf:register {"event_id": "...", "sequence": "*45#"}
       ↓
  DTMFManager._redis_subscriber() recibe el mensaje
       ↓
  Agrega la secuencia al dict interno registered_sequences
       ↓
  AudioLineInput alimenta chunks al DTMFDetector
       ↓
  DTMFManager._check_loop() periódicamente llama a detector.check_sequences()
       ↓
  Si hay match → Redis PUBLISH dtmf:match {"event_id", "sequence", "timestamp"}
       ↓
  Scheduler._redis_dtmf_listener() recibe y ejecuta el evento
"""

import json
import logging
import threading
import time
from datetime import datetime, timezone
from typing import Optional, Dict, Callable

import redis

from app.engine.dtmf_detector import DTMFDetector
from app.engine.audio_line_input import AudioLineInput
from app.config import settings

logger = logging.getLogger(__name__)

# Canales Redis para comunicación DTMF
REDIS_CHAN_REGISTER = "dtmf:register"
REDIS_CHAN_UNREGISTER = "dtmf:unregister"
REDIS_CHAN_MATCH = "dtmf:match"

# Intervalo de verificación del búfer (segundos)
CHECK_INTERVAL_SEC = 0.1  # Cada 100ms — suficientemente rápido para DTMF


class DTMFManager:
    """
    Orquestador central del sistema de detección DTMF.

    Gestiona la conexión al stream remoto, el detector Goertzel,
    el registro de secuencias y la publicación de matches vía Redis.

    Args:
        redis_host: Host de Redis (default: de settings)
        redis_port: Puerto de Redis (default: de settings)
        check_interval: Intervalo de verificación del búfer (segundos)
    """

    def __init__(
        self,
        redis_host: Optional[str] = None,
        redis_port: Optional[int] = None,
        check_interval: float = CHECK_INTERVAL_SEC,
    ):
        self._redis_host = redis_host or settings.redis_host
        self._redis_port = redis_port or settings.redis_port
        self._check_interval = check_interval

        # Detector DTMF (núcleo DSP)
        self.detector = DTMFDetector()

        # Línea de entrada de audio remoto
        self._line_input = AudioLineInput(
            detector=self.detector,
            on_match=self._on_dtmf_match,
        )

        # Secuencias registradas: {event_id: sequence}
        # Este dict se mantiene sincronizado con el Scheduler vía Redis
        self._registered_sequences: Dict[str, str] = {}

        # Lock para acceso thread-safe al dict de secuencias
        self._seq_lock = threading.RLock()

        # Hilo de verificación periódica del búfer
        self._check_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()

        # Conexión Redis (para Pub/Sub)
        self._redis_client: Optional[redis.Redis] = None
        self._redis_pubsub: Optional[redis.client.PubSub] = None
        self._redis_sub_thread: Optional[threading.Thread] = None

        # Callback externo opcional (para integración con RadioEngine)
        self._external_on_match: Optional[Callable[[str, str], None]] = None

        # Estadísticas
        self._matches_fired: int = 0

        logger.info("DTMFManager inicializado")

    # ─── Propiedades ─────────────────────────────────────────────────────

    @property
    def is_running(self) -> bool:
        """Indica si el manager está activo (verificando el búfer)."""
        return self._check_thread is not None and self._check_thread.is_alive()

    @property
    def is_input_connected(self) -> bool:
        """Indica si la línea de entrada remota está conectada."""
        return self._line_input.is_connected

    @property
    def registered_count(self) -> int:
        """Cantidad de secuencias DTMF registradas actualmente."""
        with self._seq_lock:
            return len(self._registered_sequences)

    @property
    def matches_fired(self) -> int:
        """Cantidad de matches disparados desde el inicio."""
        return self._matches_fired

    # ─── Control de Ciclo de Vida ────────────────────────────────────────

    def start(self, input_url: Optional[str] = None):
        """
        Inicia el DTMFManager.

        Conecta al stream remoto (si se proporciona URL), inicia el hilo
        de verificación del búfer y se suscribe a los canales Redis.

        Args:
            input_url: URL opcional del stream remoto a escuchar
        """
        if self.is_running:
            logger.warning("DTMFManager ya está en ejecución")
            return

        self._stop_event.clear()

        # Conectar a Redis
        self._connect_redis()

        # Iniciar suscripción Redis (para recibir registros/bajas)
        self._start_redis_subscriber()

        # Iniciar línea de entrada remota
        if input_url:
            self._line_input.start(input_url)

        # Iniciar hilo de verificación del búfer
        self._check_thread = threading.Thread(
            target=self._check_loop,
            daemon=True,
            name="dtmf-check",
        )
        self._check_thread.start()

        logger.info("DTMFManager iniciado")

    def stop(self):
        """
        Detiene el DTMFManager de forma ordenada.

        Detiene la línea de entrada, el hilo de verificación y
        la suscripción Redis.
        """
        logger.info("Deteniendo DTMFManager...")

        # Detener línea de entrada
        self._line_input.stop()

        # Señalizar parada del hilo de verificación
        self._stop_event.set()

        # Detener suscripción Redis
        self._stop_redis_subscriber()

        # Esperar hilo de verificación
        if self._check_thread and self._check_thread.is_alive():
            self._check_thread.join(timeout=3.0)
            self._check_thread = None

        # Cerrar conexión Redis
        self._close_redis()

        logger.info("DTMFManager detenido")

    # ─── Gestión de Stream Remoto ────────────────────────────────────────

    def start_input(self, url: str):
        """
        Inicia o cambia la fuente de audio remota.

        Args:
            url: URL del stream remoto (ej. "http://nacional.stream:8000/live")
        """
        self._line_input.start(url)

    def stop_input(self):
        """Detiene la fuente de audio remota."""
        self._line_input.stop()

    def set_input_url(self, url: str):
        """
        Cambia la URL del stream remoto en caliente.

        Args:
            url: Nueva URL del stream
        """
        self._line_input.set_url(url)

    # ─── Registro de Secuencias ──────────────────────────────────────────

    def register_sequence(self, event_id: str, sequence: str):
        """
        Registra una secuencia DTMF para ser detectada.

        Args:
            event_id: ID del evento del scheduler
            sequence: Secuencia DTMF a detectar (ej. "*45#", "123A")
        """
        if not event_id or not sequence:
            logger.warning(f"Registro DTMF inválido: event_id={event_id}, seq={sequence}")
            return

        with self._seq_lock:
            self._registered_sequences[event_id] = sequence

        logger.info(f"Secuencia DTMF registrada: '{sequence}' → evento {event_id}")

        # Publicar en Redis para sincronización
        self._publish_register(event_id, sequence)

    def unregister_sequence(self, event_id: str):
        """
        Elimina una secuencia DTMF registrada.

        Args:
            event_id: ID del evento a eliminar
        """
        with self._seq_lock:
            if event_id in self._registered_sequences:
                seq = self._registered_sequences.pop(event_id)
                logger.info(f"Secuencia DTMF eliminada: '{seq}' → evento {event_id}")

                # Publicar en Redis para sincronización
                self._publish_unregister(event_id)

    def get_registered_sequences(self) -> Dict[str, str]:
        """Retorna una copia del dict de secuencias registradas."""
        with self._seq_lock:
            return dict(self._registered_sequences)

    # ─── Callback Externo ────────────────────────────────────────────────

    def set_on_match(self, callback: Callable[[str, str], None]):
        """
        Establece un callback externo para cuando se detecte un match.

        Este callback es llamado desde el hilo de verificación, por lo que
        debe ser thread-safe. Se usa para notificar al RadioEngine.

        Args:
            callback: Función que recibe (event_id, sequence)
        """
        self._external_on_match = callback

    # ─── Hilo de Verificación del Búfer ──────────────────────────────────

    def _check_loop(self):
        """
        Bucle principal de verificación del búfer de dígitos.

        Ejecuta en un hilo separado. Periódicamente (cada CHECK_INTERVAL_SEC)
        verifica si el búfer del detector coincide con alguna secuencia
        registrada.

        Cuando hay un match:
          1. Publica en Redis (canal dtmf:match)
          2. Llama al callback externo si está configurado
          3. Resetea el búfer del detector para evitar matches duplicados
        """
        logger.info("Hilo de verificación DTMF iniciado")

        while not self._stop_event.is_set():
            try:
                # Obtener secuencias registradas (thread-safe)
                with self._seq_lock:
                    if not self._registered_sequences:
                        # Sin secuencias registradas, dormir más tiempo
                        self._stop_event.wait(self._check_interval * 10)
                        continue

                    seqs = dict(self._registered_sequences)

                # Verificar si el búfer coincide con alguna secuencia
                match = self.detector.check_sequences(seqs)

                if match is not None:
                    event_id, sequence = match

                    # Publicar match en Redis
                    self._publish_match(event_id, sequence)

                    # Llamar callback externo
                    if self._external_on_match:
                        try:
                            self._external_on_match(event_id, sequence)
                        except Exception as e:
                            logger.error(f"Error en callback externo DTMF: {e}")

                    # Limpiar el búfer para evitar matches duplicados
                    self.detector.reset()

                    self._matches_fired += 1

                # Esperar antes de la siguiente verificación
                self._stop_event.wait(self._check_interval)

            except Exception as e:
                logger.error(f"Error en bucle de verificación DTMF: {e}")
                self._stop_event.wait(self._check_interval)

        logger.info("Hilo de verificación DTMF terminado")

    # ─── Redis Pub/Sub ───────────────────────────────────────────────────

    def _connect_redis(self):
        """Conecta a Redis."""
        try:
            self._redis_client = redis.Redis(
                host=self._redis_host,
                port=self._redis_port,
                decode_responses=True,
            )
            # Verificar conexión
            self._redis_client.ping()
            logger.info("DTMFManager conectado a Redis")
        except Exception as e:
            logger.error(f"Error conectando a Redis: {e}")
            self._redis_client = None

    def _close_redis(self):
        """Cierra la conexión Redis."""
        if self._redis_pubsub:
            try:
                self._redis_pubsub.close()
            except Exception:
                pass
            self._redis_pubsub = None

        if self._redis_client:
            try:
                self._redis_client.close()
            except Exception:
                pass
            self._redis_client = None

    def _start_redis_subscriber(self):
        """
        Inicia un hilo que escucha los canales Redis de registro/baja.

        Esto permite que el DTMFManager se mantenga sincronizado con
        el Scheduler incluso si los eventos se crean desde otra instancia
        o mediante la API directamente.
        """
        if not self._redis_client:
            logger.warning("No hay conexión Redis para suscripción DTMF")
            return

        try:
            self._redis_pubsub = self._redis_client.pubsub()
            self._redis_pubsub.subscribe(
                REDIS_CHAN_REGISTER,
                REDIS_CHAN_UNREGISTER,
            )

            self._redis_sub_thread = threading.Thread(
                target=self._redis_subscriber_loop,
                daemon=True,
                name="dtmf-redis-sub",
            )
            self._redis_sub_thread.start()
            logger.info("Suscripción Redis DTMF iniciada")
        except Exception as e:
            logger.error(f"Error iniciando suscripción Redis: {e}")

    def _stop_redis_subscriber(self):
        """Detiene el hilo de suscripción Redis."""
        if self._redis_pubsub:
            try:
                self._redis_pubsub.unsubscribe(
                    REDIS_CHAN_REGISTER,
                    REDIS_CHAN_UNREGISTER,
                )
            except Exception:
                pass

    def _redis_subscriber_loop(self):
        """
        Bucle del hilo de suscripción Redis.

        Escucha los canales dtmf:register y dtmf:unregister para
        mantener sincronizado el dict de secuencias registradas.
        """
        logger.debug("Hilo suscriptor Redis DTMF iniciado")

        while not self._stop_event.is_set():
            try:
                if not self._redis_pubsub:
                    break

                message = self._redis_pubsub.get_message(
                    timeout=1.0,
                    ignore_subscribe_messages=True,
                )

                if message is None:
                    continue

                channel = message.get("channel", "")
                data = message.get("data", "")

                if not data:
                    continue

                try:
                    payload = json.loads(data)
                except json.JSONDecodeError:
                    logger.warning(f"Mensaje Redis DTMF inválido: {data}")
                    continue

                if channel == REDIS_CHAN_REGISTER:
                    event_id = payload.get("event_id", "")
                    sequence = payload.get("sequence", "")
                    if event_id and sequence:
                        with self._seq_lock:
                            self._registered_sequences[event_id] = sequence
                        logger.debug(
                            f"Secuencia registrada vía Redis: '{sequence}' → {event_id}"
                        )

                elif channel == REDIS_CHAN_UNREGISTER:
                    event_id = payload.get("event_id", "")
                    if event_id:
                        with self._seq_lock:
                            self._registered_sequences.pop(event_id, None)
                        logger.debug(f"Secuencia eliminada vía Redis: {event_id}")

            except Exception as e:
                logger.error(f"Error en suscriptor Redis DTMF: {e}")
                self._stop_event.wait(1.0)

        logger.debug("Hilo suscriptor Redis DTMF terminado")

    # ─── Publicación en Redis ────────────────────────────────────────────

    def _publish_register(self, event_id: str, sequence: str):
        """
        Publica un registro de secuencia en Redis.

        Args:
            event_id: ID del evento
            sequence: Secuencia DTMF
        """
        if not self._redis_client:
            return
        try:
            payload = json.dumps({
                "event_id": event_id,
                "sequence": sequence,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            self._redis_client.publish(REDIS_CHAN_REGISTER, payload)
        except Exception as e:
            logger.error(f"Error publicando registro DTMF en Redis: {e}")

    def _publish_unregister(self, event_id: str):
        """
        Publica una baja de secuencia en Redis.

        Args:
            event_id: ID del evento a dar de baja
        """
        if not self._redis_client:
            return
        try:
            payload = json.dumps({
                "event_id": event_id,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            self._redis_client.publish(REDIS_CHAN_UNREGISTER, payload)
        except Exception as e:
            logger.error(f"Error publicando baja DTMF en Redis: {e}")

    def _publish_match(self, event_id: str, sequence: str):
        """
        Publica un match de secuencia DTMF en Redis.

        Este es el mensaje que el Scheduler escucha para disparar eventos.

        Args:
            event_id: ID del evento que coincide
            sequence: Secuencia DTMF detectada
        """
        if not self._redis_client:
            return
        try:
            payload = json.dumps({
                "event_id": event_id,
                "sequence": sequence,
                "timestamp": datetime.now(timezone.utc).isoformat(),
            })
            self._redis_client.publish(REDIS_CHAN_MATCH, payload)
            logger.info(
                f"📢 DTMF Match publicado en Redis: "
                f"secuencia='{sequence}', evento={event_id}"
            )
        except Exception as e:
            logger.error(f"Error publicando match DTMF en Redis: {e}")

    # ─── Callback interno ────────────────────────────────────────────────

    def _on_dtmf_match(self, event_id: str, sequence: str):
        """
        Callback llamado desde AudioLineInput cuando se detecta un match.

        Este método es thread-safe y simplemente registra el match.
        La publicación en Redis se maneja desde el hilo de verificación.

        Args:
            event_id: ID del evento
            sequence: Secuencia detectada
        """
        logger.debug(f"Match DTMF directo: '{sequence}' → {event_id}")

    # ─── Utilidades ──────────────────────────────────────────────────────

    def get_stats(self) -> dict:
        """Retorna estadísticas completas del sistema DTMF."""
        return {
            "running": self.is_running,
            "input_connected": self.is_input_connected,
            "input_url": self._line_input.url,
            "registered_sequences": self.registered_count,
            "matches_fired": self._matches_fired,
            "detector": self.detector.get_stats(),
            "input": self._line_input.get_stats(),
        }

    def reset_detector(self):
        """Reinicia el detector DTMF (limpia búfer y estado)."""
        self.detector.reset()
        logger.debug("Detector DTMF reiniciado manualmente")
