"""
test_dtmf_relay.py — Validación matemática del pipeline DSP Goertzel.

Cloud Radio ALOM
───────────────────────────────────────────────────────
Este script genera tonos DTMF sintéticos con NumPy puro y los
inyecta en el DTMFDetector para verificar:

  1. Detección individual de cada dígito (sin falsos positivos)
  2. Búfer circular almacena la secuencia exacta
  3. check_sequences() detecta el match de cadena completa
  4. Medición de latencia desde inyección hasta detonación

Uso:
    python backend/tests/test_dtmf_relay.py
    pytest backend/tests/test_dtmf_relay.py -v --tb=short

Dependencias:
    numpy, pytest (opcional)
"""

import math
import time
import logging
import sys
from pathlib import Path

import numpy as np

# ─── Añadir backend al path para imports absolutos ─────────────
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.engine.dtmf_detector import DTMFDetector, LOW_FREQUENCIES, HIGH_FREQUENCIES, DTMF_CHAR_MAP

logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# ─── Constantes de prueba ──────────────────────────────────────
SAMPLE_RATE = 44100
CHUNK_FRAMES = 1024
TONE_DURATION_MS = 100       # 100ms por tono
SILENCE_DURATION_MS = 50     # 50ms de silencio entre tonos
NOISE_FLOOR = 0.005          # Ruido de fondo simulado (amplitud pico)

# Mapa de frecuencias DTMF para síntesis
DTMF_FREQ_MAP: dict[str, tuple[float, float]] = {
    "1": (697, 1209), "2": (697, 1336), "3": (697, 1477), "A": (697, 1633),
    "4": (770, 1209), "5": (770, 1336), "6": (770, 1477), "B": (770, 1633),
    "7": (852, 1209), "8": (852, 1336), "9": (852, 1477), "C": (852, 1633),
    "*": (941, 1209), "0": (941, 1336), "#": (941, 1477), "D": (941, 1633),
}


# ═══════════════════════════════════════════════════════════════
#  GENERACIÓN DE TONOS SINTÉTICOS
# ═══════════════════════════════════════════════════════════════

def generate_dtmf_tone(
    char: str,
    duration_ms: int = TONE_DURATION_MS,
    samplerate: int = SAMPLE_RATE,
    stereo: bool = True,
) -> np.ndarray:
    """
    Genera un tono DTMF puro para el carácter especificado.

    La salida es estéreo interleaved (L,R,L,R,...) por defecto,
    simulando el formato de audio que recibe el DTMFDetector
    desde el pipeline de PyAV (audio_line_input.py).

    Fórmula:
        x(t) = sin(2π · f_low · t) + sin(2π · f_high · t)

    Args:
        char: Carácter DTMF ('0'-'9', '*', '#', 'A'-'D')
        duration_ms: Duración del tono en milisegundos
        samplerate: Frecuencia de muestreo en Hz
        stereo: Si True (default), retorna estéreo interleaved.
                Si False, retorna mono (útil para debugging).

    Returns:
        Array numpy Float32 con la señal del tono, normalizada
        a rango [-1.0, 1.0].
        Forma: (N*2,) si stereo=True, (N,) si stereo=False
    """
    if char not in DTMF_FREQ_MAP:
        raise ValueError(f"Carácter DTMF inválido: '{char}'")

    f_low, f_high = DTMF_FREQ_MAP[char]
    n_samples = int(samplerate * duration_ms / 1000.0)
    t = np.arange(n_samples, dtype=np.float32) / samplerate

    # x(t) = sin(2π·f_low·t) + sin(2π·f_high·t)
    tone = np.sin(2.0 * math.pi * f_low * t) + np.sin(2.0 * math.pi * f_high * t)

    # Normalizar a [-1.0, 1.0] (el pico de suma de dos senos es 2.0)
    tone *= 0.5

    if stereo:
        # Convertir a estéreo interleaved: L=R para cada frame
        stereo_tone = np.empty(n_samples * 2, dtype=np.float32)
        stereo_tone[0::2] = tone  # L
        stereo_tone[1::2] = tone  # R
        return stereo_tone

    return tone.astype(np.float32)


def generate_silence(
    duration_ms: int = SILENCE_DURATION_MS,
    samplerate: int = SAMPLE_RATE,
    noise_floor: float = NOISE_FLOOR,
    stereo: bool = True,
) -> np.ndarray:
    """
    Genera un bloque de silencio con ruido de fondo simulado.

    Args:
        duration_ms: Duración en milisegundos
        samplerate: Frecuencia de muestreo
        noise_floor: Amplitud del ruido blanco (0.0 = silencio perfecto)
        stereo: Si True (default), retorna estéreo interleaved.

    Returns:
        Array numpy Float32
    """
    n_frames = int(samplerate * duration_ms / 1000.0)
    if stereo:
        n_samples = n_frames * 2
    else:
        n_samples = n_frames

    if noise_floor > 0:
        noise = np.random.randn(n_samples).astype(np.float32) * noise_floor
        if stereo:
            # Hacer que L y R sean iguales para evitar cancelación de fase
            noise = noise.reshape(-1, 2).mean(axis=1).repeat(2)
        return noise
    return np.zeros(n_samples, dtype=np.float32)


def generate_dtmf_sequence(
    sequence: str,
    tone_duration_ms: int = TONE_DURATION_MS,
    silence_duration_ms: int = SILENCE_DURATION_MS,
    samplerate: int = SAMPLE_RATE,
    noise_floor: float = NOISE_FLOOR,
) -> np.ndarray:
    """
    Construye una ráfaga completa de tonos DTMF separados por silencio.

    Ejemplo:
        generate_dtmf_sequence("*45#") → [tono_*][silencio][tono_4][silencio]
                                        [tono_5][silencio][tono_#]

    Args:
        sequence: Cadena de caracteres DTMF (ej. "*45#", "123A")
        tone_duration_ms: Duración de cada tono
        silence_duration_ms: Duración del silencio entre tonos
        samplerate: Frecuencia de muestreo
        noise_floor: Amplitud del ruido de fondo

    Returns:
        Array numpy Float32 con la ráfaga completa
    """
    parts: list[np.ndarray] = []
    for i, char in enumerate(sequence):
        if i > 0:
            parts.append(generate_silence(silence_duration_ms, samplerate, noise_floor))
        parts.append(generate_dtmf_tone(char, tone_duration_ms, samplerate))

    return np.concatenate(parts).astype(np.float32)


# ═══════════════════════════════════════════════════════════════
#  FUNCIONES DE PRUEBA
# ═══════════════════════════════════════════════════════════════

def feed_signal_to_detector(
    detector: DTMFDetector,
    signal: np.ndarray,
    chunk_frames: int = CHUNK_FRAMES,
    trailing_silence_chunks: int = 5,
) -> list[str]:
    """
    Divide una señal en chunks y los alimenta secuencialmente al detector.

    La señal debe estar en formato estéreo interleaved (L,R,L,R,...)
    simulando el formato que recibe el detector desde audio_line_input.py.

    El detector espera chunks de `chunk_frames * 2` samples (1024 frames
    estéreo = 2048 samples). Después de la señal, alimenta chunks de
    silencio para que el detector pueda emitir los dígitos acumulados
    (el detector emite dígitos al detectar silencio después de un tono
    estable).

    Args:
        detector: Instancia de DTMFDetector
        signal: Señal Float32 estéreo interleaved
        chunk_frames: Tamaño del chunk en FRAMES (no samples).
                      Cada frame estéreo = 2 samples.
        trailing_silence_chunks: Chunks de silencio post-señal

    Returns:
        Lista de dígitos detectados en orden
    """
    detected: list[str] = []
    original_feed = detector.feed

    def patched_feed(samples: np.ndarray) -> str | None:
        result = original_feed(samples)
        if result is not None:
            detected.append(result)
        return result

    detector.feed = patched_feed  # type: ignore[method-assign]

    # El detector espera chunks de chunk_frames * 2 samples
    # (estéreo interleaved: L,R por cada frame)
    chunk_samples = chunk_frames * 2

    # Dividir señal en chunks
    n_chunks = len(signal) // chunk_samples
    for i in range(n_chunks):
        chunk = signal[i * chunk_samples : (i + 1) * chunk_samples]
        detector.feed(chunk)

    # Alimentar silencio post-señal para forzar emisión de dígitos
    silence_chunk = np.zeros(chunk_samples, dtype=np.float32)
    for _ in range(trailing_silence_chunks):
        detector.feed(silence_chunk)

    # Restaurar método original
    detector.feed = original_feed

    return detected


def test_individual_digits():
    """
    Test 1: Verifica que cada uno de los 16 dígitos DTMF se detecte
    correctamente sin falsos positivos.
    """
    print("\n" + "=" * 60)
    print("TEST 1: Detección individual de dígitos DTMF")
    print("=" * 60)

    all_chars = list("1234567890*#ABCD")
    failures: list[str] = []

    for char in all_chars:
        detector = DTMFDetector(
            sample_rate=SAMPLE_RATE,
            chunk_frames=CHUNK_FRAMES,
            threshold=2.5e7,
            min_digit_duration_frames=3,
            buffer_size=10,
            inter_digit_gap_frames=2,
        )

        # Generar tono de 150ms para asegurar detección
        tone = generate_dtmf_tone(char, duration_ms=150)
        detected = feed_signal_to_detector(detector, tone)

        if len(detected) == 1 and detected[0] == char:
            print(f"  ✓ '{char}' detectado correctamente")
        elif len(detected) == 0:
            print(f"  ✗ '{char}' NO detectado (falso negativo)")
            failures.append(char)
        else:
            print(f"  ✗ '{char}' → {detected} (múltiples detecciones)")
            failures.append(char)

    assert len(failures) == 0, (
        f"Fallaron {len(failures)} dígitos: {failures}"
    )
    print(f"\n  ✓ Todos los {len(all_chars)} dígitos pasaron.")
    return True


def test_buffer_sequence():
    """
    Test 2: Verifica que el búfer circular almacene la secuencia
    exacta de dígitos detectados.
    """
    print("\n" + "=" * 60)
    print("TEST 2: Búfer circular — secuencia '*45#'")
    print("=" * 60)

    detector = DTMFDetector(
        sample_rate=SAMPLE_RATE,
        chunk_frames=CHUNK_FRAMES,
        threshold=2.5e7,
        min_digit_duration_frames=3,
        buffer_size=10,
        inter_digit_gap_frames=2,
    )

    # Generar ráfaga completa
    signal = generate_dtmf_sequence("*45#")
    detected = feed_signal_to_detector(detector, signal)

    print(f"  Dígitos detectados: {detected}")
    print(f"  Búfer del detector: {list(detector._digit_buffer)}")

    # Verificar que el búfer contiene la secuencia exacta
    expected = ["*", "4", "5", "#"]
    buffer_list = list(detector._digit_buffer)

    assert buffer_list == expected, (
        f"Búfer esperado {expected}, obtenido {buffer_list}"
    )
    print("  ✓ Búfer contiene la secuencia exacta '*45#'")
    return True


def test_sequence_match():
    """
    Test 3: Verifica que check_sequences() detecte el match de
    una cadena completa registrada.
    """
    print("\n" + "=" * 60)
    print("TEST 3: Match de secuencia completa")
    print("=" * 60)

    detector = DTMFDetector(
        sample_rate=SAMPLE_RATE,
        chunk_frames=CHUNK_FRAMES,
        threshold=2.5e7,
        min_digit_duration_frames=3,
        buffer_size=10,
        inter_digit_gap_frames=2,
    )

    # Registrar secuencia de prueba (se pasa como dict a check_sequences)
    test_event_id = "test_event_001"
    test_sequence = "*45#"
    registered = {test_event_id: test_sequence}
    print(f"  Secuencia registrada: '{test_sequence}' (id={test_event_id})")

    # Generar ráfaga y alimentar
    signal = generate_dtmf_sequence(test_sequence)
    feed_signal_to_detector(detector, signal)

    # Verificar match
    match = detector.check_sequences(registered)
    print(f"  Match encontrado: {match}")

    assert match is not None, (
        f"No se detectó match para secuencia '{test_sequence}'"
    )
    match_event_id, match_sequence = match
    assert match_event_id == test_event_id, (
        f"Event ID incorrecto: esperado '{test_event_id}', obtenido '{match_event_id}'"
    )
    assert match_sequence == test_sequence, (
        f"Secuencia incorrecta: esperada '{test_sequence}', "
        f"obtenida '{match_sequence}'"
    )
    print(f"  ✓ Match confirmado: event_id={match_event_id}, sequence='{match_sequence}'")
    return True


def test_no_false_positive():
    """
    Test 4: Verifica que no haya falsos positivos con ruido blanco.
    """
    print("\n" + "=" * 60)
    print("TEST 4: Falsos positivos — ruido blanco")
    print("=" * 60)

    detector = DTMFDetector(
        sample_rate=SAMPLE_RATE,
        chunk_frames=CHUNK_FRAMES,
        threshold=2.5e7,
        min_digit_duration_frames=3,
        buffer_size=10,
        inter_digit_gap_frames=2,
    )

    # Generar 2 segundos de ruido blanco puro (estéreo interleaved)
    n_frames = 2 * SAMPLE_RATE
    noise = np.random.randn(n_frames * 2).astype(np.float32) * 0.3

    detected = feed_signal_to_detector(detector, noise)

    assert len(detected) == 0, (
        f"Se detectaron {len(detected)} dígitos con ruido blanco: {detected}"
    )
    print(f"  ✓ Sin falsos positivos ({len(detected)} detecciones en 2s de ruido)")
    return True


def test_latency_measurement():
    """
    Test 5: Mide la latencia desde la inyección del primer chunk
    hasta la detonación del match.
    """
    print("\n" + "=" * 60)
    print("TEST 5: Medición de latencia")
    print("=" * 60)

    detector = DTMFDetector(
        sample_rate=SAMPLE_RATE,
        chunk_frames=CHUNK_FRAMES,
        threshold=2.5e7,
        min_digit_duration_frames=3,
        buffer_size=10,
        inter_digit_gap_frames=2,
    )

    test_sequence = "123A"
    test_event_id = "latency_test"
    registered = {test_event_id: test_sequence}

    # Generar ráfaga
    signal = generate_dtmf_sequence(test_sequence)

    # Dividir en chunks (cada chunk = CHUNK_FRAMES * 2 samples estéreo)
    chunk_samples = CHUNK_FRAMES * 2
    n_chunks = len(signal) // chunk_samples
    match_detected = False
    match_time = 0.0
    match_chunks = 0
    start_time = time.perf_counter()

    # Fase 1: Alimentar toda la ráfaga
    for i in range(n_chunks):
        chunk = signal[i * chunk_samples : (i + 1) * chunk_samples]
        detector.feed(chunk)

    # Fase 2: Alimentar silencio post-señal para que el detector
    # emita los dígitos acumulados (el detector emite dígitos al
    # detectar silencio después de un tono estable)
    silence_chunk = np.zeros(chunk_samples, dtype=np.float32)
    for i in range(10):
        detector.feed(silence_chunk)

        match = detector.check_sequences(registered)
        if match is not None and not match_detected:
            match_time = time.perf_counter()
            match_detected = True
            match_chunks = n_chunks + i + 1
            break

    elapsed_ms = (match_time - start_time) * 1000.0

    assert match_detected, "No se detectó el match de latencia"
    print(f"  Secuencia: '{test_sequence}'")
    print(f"  Latencia total: {elapsed_ms:.2f} ms")
    print(f"  Chunks procesados hasta match: {match_chunks}")

    # La latencia debe ser menor a 1.5 segundos para una secuencia de 4 dígitos
    # (incluyendo el silencio post-señal necesario para emitir dígitos)
    assert elapsed_ms < 1500.0, (
        f"Latencia demasiado alta: {elapsed_ms:.2f} ms (límite: 1500 ms)"
    )
    print("  ✓ Latencia dentro del límite (< 1500 ms)")
    return True


# ═══════════════════════════════════════════════════════════════
#  MAIN
# ═══════════════════════════════════════════════════════════════

def run_all_tests():
    """Ejecuta todos los tests y reporta resultados."""
    print("\n")
    print("╔══════════════════════════════════════════════════════╗")
    print("║   DTMF Detector — Test Suite de Validación DSP      ║")
    print("║   Cloud Radio ALOM                                  ║")
    print("╚══════════════════════════════════════════════════════╝")
    print(f"  Sample rate: {SAMPLE_RATE} Hz")
    print(f"  Chunk size:  {CHUNK_FRAMES} frames ({CHUNK_FRAMES / SAMPLE_RATE * 1000:.1f} ms)")
    print(f"  Tone dur:    {TONE_DURATION_MS} ms")
    print(f"  Silence dur: {SILENCE_DURATION_MS} ms")
    print(f"  Noise floor: {NOISE_FLOOR}")
    print()

    tests = [
        ("Detección individual", test_individual_digits),
        ("Búfer de secuencia", test_buffer_sequence),
        ("Match de secuencia", test_sequence_match),
        ("Falsos positivos", test_no_false_positive),
        ("Medición de latencia", test_latency_measurement),
    ]

    passed = 0
    failed = 0

    for name, func in tests:
        try:
            func()
            passed += 1
            print(f"\n  ✅ {name}: PASÓ")
        except AssertionError as e:
            failed += 1
            print(f"\n  ❌ {name}: FALLÓ — {e}")
        except Exception as e:
            failed += 1
            print(f"\n  💥 {name}: ERROR — {e}")

    print("\n" + "=" * 60)
    print(f"  RESULTADO: {passed} pasaron, {failed} fallaron "
          f"({passed + failed} total)")
    print("=" * 60)

    return failed == 0


if __name__ == "__main__":
    success = run_all_tests()
    sys.exit(0 if success else 1)
