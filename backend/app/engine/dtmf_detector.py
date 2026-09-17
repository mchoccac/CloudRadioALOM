"""
Detector de Tonos DTMF — Algoritmo de Goertzel optimizado con NumPy.

Cloud Radio ALOM
───────────────────────────────────────────────────────
Este módulo implementa el algoritmo de Goertzel de segundo orden
para detectar tonos DTMF (Dual-Tone Multi-Frequency) en tiempo real
dentro de un flujo de audio PCM.

Arquitectura:
  - Procesa chunks de 1024 samples (~23ms a 44100Hz)
  - Calcula la energía presente en cada una de las 8 frecuencias DTMF
  - Cuando un par (frecuencia baja + frecuencia alta) supera el umbral,
    emite el dígito correspondiente
  - Mantiene un búfer circular con los últimos N dígitos detectados
  - Compara el búfer contra secuencias registradas para detectar matches

Frecuencias DTMF estándar (ITU-T Q.23):
  Grupo bajo:   697, 770, 852, 941 Hz
  Grupo alto:  1209, 1336, 1477, 1633 Hz

  Matriz de caracteres:
          1209 Hz  1336 Hz  1477 Hz  1633 Hz
   697 Hz    1        2        3        A
   770 Hz    4        5        6        B
   852 Hz    7        8        9        C
   941 Hz    *        0        #        D

El algoritmo de Goertzel de 2º orden requiere solo:
  - 2 variables de estado por frecuencia (Q1, Q2)
  - 1 multiplicación y 2 sumas por sample por frecuencia
  - Para 8 frecuencias × 1024 samples ≈ 8,192 operaciones por chunk
  - Esto es ~350,000 operaciones/segundo — negligible para CPU moderna
"""

import math
import logging
from collections import deque
from typing import Optional, Dict, Tuple, List
import numpy as np

logger = logging.getLogger(__name__)

# ─── Constantes DTMF ─────────────────────────────────────────────────────

# Frecuencias estándar DTMF (ITU-T Q.23)
LOW_FREQUENCIES = [697, 770, 852, 941]
HIGH_FREQUENCIES = [1209, 1336, 1477, 1633]

# Mapa de caracteres DTMF: (freq_low_idx, freq_high_idx) → carácter
DTMF_CHAR_MAP: Dict[Tuple[int, int], str] = {
    (0, 0): "1", (0, 1): "2", (0, 2): "3", (0, 3): "A",
    (1, 0): "4", (1, 1): "5", (1, 2): "6", (1, 3): "B",
    (2, 0): "7", (2, 1): "8", (2, 2): "9", (2, 3): "C",
    (3, 0): "*", (3, 1): "0", (3, 2): "#", (3, 3): "D",
}

# Sample rate por defecto (coincide con radio_engine.py)
SAMPLE_RATE = 44100

# Tamaño de chunk por defecto (coincide con CHUNK_FRAMES en radio_engine.py)
CHUNK_FRAMES = 1024


class DTMFDetector:
    """
    Detector de tonos DTMF usando el algoritmo de Goertzel de segundo orden.

    Procesa chunks de audio PCM y detecta caracteres DTMF en tiempo real.
    Mantiene un búfer circular de los últimos dígitos detectados y puede
    compararlos contra secuencias registradas para disparar eventos.

    Args:
        sample_rate: Frecuencia de muestreo del audio (Hz)
        chunk_frames: Tamaño del chunk en frames (por canal)
        threshold: Umbral de energía mínimo para considerar un tono como válido
        min_digit_duration_frames: Mínimo de frames consecutivos para validar un dígito
        buffer_size: Tamaño máximo del búfer circular de dígitos detectados
        inter_digit_gap_frames: Frames de silencio entre dígitos para separarlos
    """

    def __init__(
        self,
        sample_rate: int = SAMPLE_RATE,
        chunk_frames: int = CHUNK_FRAMES,
        threshold: float = 2.5e7,       # Umbral de energía Goertzel
        min_digit_duration_frames: int = 3,  # ~69ms a 44100Hz (3 chunks × 1024)
        buffer_size: int = 10,           # Últimos 10 dígitos en búfer
        inter_digit_gap_frames: int = 2, # ~46ms de silencio entre dígitos
    ):
        self.sample_rate = sample_rate
        self.chunk_frames = chunk_frames
        self.threshold = threshold
        self.min_digit_duration_frames = min_digit_duration_frames
        self.buffer_size = buffer_size
        self.inter_digit_gap_frames = inter_digit_gap_frames

        # Pre-calcular coeficientes Goertzel para cada frecuencia
        # El coeficiente es: 2 * cos(2π * freq / sample_rate)
        self._coeffs_low = [
            2.0 * math.cos(2.0 * math.pi * freq / sample_rate)
            for freq in LOW_FREQUENCIES
        ]
        self._coeffs_high = [
            2.0 * math.cos(2.0 * math.pi * freq / sample_rate)
            for freq in HIGH_FREQUENCIES
        ]

        # Variables de estado Goertzel (Q1, Q2) para cada frecuencia
        # Se reinician por cada chunk procesado
        self._state_low = [0.0, 0.0] * len(LOW_FREQUENCIES)  # [Q1_0, Q2_0, Q1_1, Q2_1, ...]
        self._state_high = [0.0, 0.0] * len(HIGH_FREQUENCIES)

        # Estado de detección de dígitos
        self._current_digit: Optional[str] = None      # Dígito que se está detectando actualmente
        self._current_digit_frames: int = 0            # Frames consecutivos del dígito actual
        self._silence_frames: int = 0                  # Frames consecutivos sin tono
        self._last_emitted_digit: Optional[str] = None # Último dígito emitido formalmente

        # Búfer circular de dígitos detectados formalmente
        self._digit_buffer: deque = deque(maxlen=buffer_size)

        # Contador de chunks procesados (estadísticas)
        self._chunks_processed: int = 0
        self._digits_detected: int = 0

    # ─── Algoritmo Goertzel ──────────────────────────────────────────────

    def _goertzel_magnitude(
        self, samples: np.ndarray, target_freq: float, coeff: float
    ) -> float:
        """
        Calcula la magnitud (energía) de una frecuencia específica en una
        ventana de samples usando el algoritmo de Goertzel de segundo orden.

        El algoritmo de Goertzel es esencialmente un filtro IIR de segundo
        orden que calcula un único bin de la DFT de manera eficiente.

        Ecuaciones de recurrencia (por sample):
            Q0 = coeff * Q1 - Q2 + sample
            Q2 = Q1
            Q1 = Q0

        Magnitud final:
            real = Q1 - Q2 * cos(ω)
            imag = Q2 * sin(ω)
            magnitud² = real² + imag²

        Args:
            samples: Array numpy 1D de samples (float32)
            target_freq: Frecuencia objetivo a detectar (Hz)
            coeff: Coeficiente pre-calculado 2*cos(2π*freq/sample_rate)

        Returns:
            Magnitud al cuadrado de la frecuencia objetivo
        """
        q1 = 0.0
        q2 = 0.0

        # Fase de recurrencia: procesar cada sample
        for sample in samples:
            q0 = coeff * q1 - q2 + sample
            q2 = q1
            q1 = q0

        # Fase de cálculo de magnitud final
        # Usamos la versión optimizada que evita calcular cos/sin por frecuencia
        # magnitud² = q1² + q2² - q1 * q2 * coeff
        magnitude_sq = q1 * q1 + q2 * q2 - q1 * q2 * coeff

        return magnitude_sq

    def _goertzel_batch(self, samples: np.ndarray) -> Tuple[List[float], List[float]]:
        """
        Calcula las magnitudes Goertzel para todas las 8 frecuencias DTMF
        en una sola pasada optimizada.

        En lugar de llamar _goertzel_magnitude 8 veces (lo que requeriría
        8 pasadas completas sobre los datos), procesamos todas las frecuencias
        simultáneamente sample por sample para mejor localidad de caché.

        Args:
            samples: Array numpy 1D de samples (float32)

        Returns:
            (magnitudes_low, magnitudes_high): Tupla con listas de magnitudes
        """
        n_low = len(LOW_FREQUENCIES)
        n_high = len(HIGH_FREQUENCIES)

        # Inicializar estados para todas las frecuencias
        # Cada frecuencia tiene 2 variables de estado (Q1, Q2)
        q1_low = [0.0] * n_low
        q2_low = [0.0] * n_low
        q1_high = [0.0] * n_high
        q2_high = [0.0] * n_high

        # Fase de recurrencia: procesar todos los samples para todas las frecuencias
        for sample in samples:
            for i in range(n_low):
                q0 = self._coeffs_low[i] * q1_low[i] - q2_low[i] + sample
                q2_low[i] = q1_low[i]
                q1_low[i] = q0

            for i in range(n_high):
                q0 = self._coeffs_high[i] * q1_high[i] - q2_high[i] + sample
                q2_high[i] = q1_high[i]
                q1_high[i] = q0

        # Calcular magnitudes al cuadrado
        magnitudes_low = []
        for i in range(n_low):
            mag_sq = (
                q1_low[i] * q1_low[i]
                + q2_low[i] * q2_low[i]
                - q1_low[i] * q2_low[i] * self._coeffs_low[i]
            )
            magnitudes_low.append(mag_sq)

        magnitudes_high = []
        for i in range(n_high):
            mag_sq = (
                q1_high[i] * q1_high[i]
                + q2_high[i] * q2_high[i]
                - q1_high[i] * q2_high[i] * self._coeffs_high[i]
            )
            magnitudes_high.append(mag_sq)

        return magnitudes_low, magnitudes_high

    # ─── Detección de Dígitos ────────────────────────────────────────────

    def _detect_digit_in_chunk(self, samples: np.ndarray) -> Optional[str]:
        """
        Detecta si hay un tono DTMF válido en el chunk de audio.

        Estrategia:
          1. Calcula la energía Goertzel para las 8 frecuencias
          2. Encuentra la frecuencia con mayor energía en cada grupo (bajo/alto)
          3. Verifica que ambas superen el umbral
          4. Verifica que la relación señal/ruido sea adecuada (evita falsos positivos)
          5. Retorna el carácter DTMF correspondiente

        Args:
            samples: Array numpy 1D de samples (float32)

        Returns:
            Carácter DTMF detectado o None si no hay tono válido
        """
        magnitudes_low, magnitudes_high = self._goertzel_batch(samples)

        # Encontrar la frecuencia con máxima energía en cada grupo
        max_low_idx = int(np.argmax(magnitudes_low))
        max_high_idx = int(np.argmax(magnitudes_high))

        max_low_mag = magnitudes_low[max_low_idx]
        max_high_mag = magnitudes_high[max_high_idx]

        # Verificar umbral mínimo
        if max_low_mag < self.threshold or max_high_mag < self.threshold:
            return None

        # Verificar relación señal/ruido: la frecuencia dominante debe ser
        # significativamente más fuerte que las otras en su grupo
        # (al menos 3x más energía que la segunda más fuerte)
        sorted_low = sorted(magnitudes_low, reverse=True)
        sorted_high = sorted(magnitudes_high, reverse=True)

        if len(sorted_low) >= 2 and sorted_low[1] > 0:
            if sorted_low[0] / sorted_low[1] < 3.0:
                return None  # Múltiples frecuencias bajas — probablemente ruido

        if len(sorted_high) >= 2 and sorted_high[1] > 0:
            if sorted_high[0] / sorted_high[1] < 3.0:
                return None  # Múltiples frecuencias altas — probablemente ruido

        # Mapear a carácter DTMF
        char = DTMF_CHAR_MAP.get((max_low_idx, max_high_idx))
        return char

    # ─── API Pública ─────────────────────────────────────────────────────

    def feed(self, chunk: np.ndarray) -> Optional[str]:
        """
        Procesa un chunk de audio PCM y retorna un carácter DTMF si se
        detecta un tono válido y estable.

        Implementa control de histéresis:
          - Un dígito debe mantenerse por al menos `min_digit_duration_frames`
            chunks consecutivos para ser emitido
          - Debe haber al menos `inter_digit_gap_frames` chunks de silencio
            entre dígitos diferentes (evita rebotes)

        Args:
            chunk: Array numpy de audio PCM.
                   Puede ser:
                     - Int16 stereo interleaved (forma: (N,) con valores int16)
                     - Float32 stereo interleaved (forma: (N,) con valores -1..1)
                     - Float32 mono (forma: (N,))
                   Se convertirá automáticamente a float32 mono para el análisis.

        Returns:
            Carácter DTMF detectado (str) o None si no hay detección estable
        """
        self._chunks_processed += 1

        # Convertir a float32 mono para el análisis
        samples = self._prepare_samples(chunk)
        if samples is None or len(samples) == 0:
            return None

        # Detectar tono en este chunk
        detected_char = self._detect_digit_in_chunk(samples)

        # ─── Máquina de estados de detección ──────────────────────────────
        # Estados: SILENCIO → DETECTANDO → EMITIDO → SILENCIO

        if detected_char is not None:
            # Se detectó un tono en este chunk

            if self._current_digit == detected_char:
                # Mismo dígito que en chunks anteriores — acumular
                self._current_digit_frames += 1
                self._silence_frames = 0
            else:
                # Cambió el dígito — reiniciar contador
                self._current_digit = detected_char
                self._current_digit_frames = 1
                self._silence_frames = 0

            # Verificar si el dígito ha sido estable el tiempo suficiente
            if (
                self._current_digit_frames >= self.min_digit_duration_frames
                and self._current_digit != self._last_emitted_digit
            ):
                # Verificar que haya pasado suficiente silencio desde el último dígito
                # (esto se maneja en la rama de silencio abajo)
                # Si no hay silencio intermedio, es el mismo dígito continuo
                pass  # La emisión se maneja al detectar silencio

        else:
            # No se detectó tono — silencio o ruido
            self._silence_frames += 1

            # Si estábamos detectando un dígito y ahora hay silencio,
            # y el dígito fue estable el tiempo suficiente → emitirlo
            if (
                self._current_digit is not None
                and self._current_digit_frames >= self.min_digit_duration_frames
                and self._current_digit != self._last_emitted_digit
            ):
                # Verificar que el silencio sea suficiente para separar dígitos
                if self._silence_frames >= self.inter_digit_gap_frames:
                    self._emit_digit(self._current_digit)
                    self._current_digit = None
                    self._current_digit_frames = 0
                    return self._last_emitted_digit

            # Si el silencio es muy largo, resetear estado
            if self._silence_frames > self.inter_digit_gap_frames * 3:
                self._current_digit = None
                self._current_digit_frames = 0

        return None

    def _prepare_samples(self, chunk: np.ndarray) -> Optional[np.ndarray]:
        """
        Prepara un chunk de audio para el análisis Goertzel.

        Convierte a float32 mono independientemente del formato de entrada.

        Args:
            chunk: Array numpy de audio en cualquier formato soportado

        Returns:
            Array 1D float32 mono listo para Goertzel, o None si no es válido
        """
        if not isinstance(chunk, np.ndarray) or chunk.size == 0:
            return None

        # Convertir a float32 si es necesario
        if chunk.dtype == np.int16:
            samples = chunk.astype(np.float32)
        elif chunk.dtype == np.int32:
            samples = chunk.astype(np.float32)
        elif chunk.dtype == np.float64:
            samples = chunk.astype(np.float32)
        elif chunk.dtype == np.float32:
            samples = chunk
        else:
            # Intentar conversión genérica
            try:
                samples = chunk.astype(np.float32)
            except Exception:
                logger.warning(f"Tipo de dato no soportado para Goertzel: {chunk.dtype}")
                return None

        # Si los valores están en rango [-1, 1] (float normalizado), escalar a int16
        if np.max(np.abs(samples)) <= 1.0:
            samples *= 32768.0

        # Si es estéreo interleaved (L,R,L,R,...), convertir a mono
        if samples.ndim == 1 and len(samples) >= 2:
            # Asumimos interleaved stereo → promedio de canales
            if len(samples) % 2 == 0:
                samples = samples.reshape(-1, 2).mean(axis=1)
            # Si es impar, asumir mono
        elif samples.ndim == 2:
            # Multi-canal: promedio de todos los canales
            samples = samples.mean(axis=0)

        return samples

    def _emit_digit(self, digit: str):
        """
        Registra formalmente un dígito detectado en el búfer circular.

        Args:
            digit: Carácter DTMF detectado
        """
        self._digit_buffer.append(digit)
        self._last_emitted_digit = digit
        self._digits_detected += 1
        logger.debug(f"DTMF detectado: '{digit}' (búfer: {''.join(self._digit_buffer)})")

    # ─── Comparación de Secuencias ───────────────────────────────────────

    def check_sequences(
        self, registered_seqs: Dict[str, str]
    ) -> Optional[Tuple[str, str]]:
        """
        Compara el búfer actual de dígitos contra un diccionario de
        secuencias registradas y retorna la primera coincidencia.

        La comparación se hace contra el sufijo del búfer, permitiendo
        que la secuencia aparezca en cualquier posición (no solo al inicio).

        Args:
            registered_seqs: Diccionario {event_id: secuencia_esperada}
                             Ej: {"evt_123": "*45#", "evt_456": "123A"}

        Returns:
            Tupla (event_id, secuencia) si hay match, None si no
        """
        if not registered_seqs or not self._digit_buffer:
            return None

        # Convertir el búfer a string para facilitar la comparación
        buffer_str = "".join(self._digit_buffer)

        for event_id, sequence in registered_seqs.items():
            if not sequence:
                continue
            # Buscar la secuencia como sufijo del búfer
            # Esto permite detectar la secuencia incluso si hay dígitos
            # anteriores en el búfer que no forman parte de ella
            if buffer_str.endswith(sequence):
                logger.info(
                    f"✅ DTMF Match: secuencia '{sequence}' detectada "
                    f"(event_id={event_id}, búfer='{buffer_str}')"
                )
                return (event_id, sequence)

        return None

    # ─── Utilidades ──────────────────────────────────────────────────────

    def reset(self):
        """Reinicia el estado interno del detector."""
        self._current_digit = None
        self._current_digit_frames = 0
        self._silence_frames = 0
        self._last_emitted_digit = None
        self._digit_buffer.clear()
        logger.debug("DTMFDetector reiniciado")

    def get_buffer_string(self) -> str:
        """Retorna el contenido actual del búfer como string."""
        return "".join(self._digit_buffer)

    def get_stats(self) -> Dict[str, int]:
        """Retorna estadísticas del detector."""
        return {
            "chunks_processed": self._chunks_processed,
            "digits_detected": self._digits_detected,
            "buffer_size": len(self._digit_buffer),
        }

    def set_threshold(self, threshold: float):
        """Ajusta el umbral de sensibilidad en caliente."""
        self.threshold = threshold
        logger.info(f"Umbral DTMF ajustado a: {threshold}")
