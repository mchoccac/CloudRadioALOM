"""
HLS Streamer — Dedicated background worker that encodes PCM audio into
low-latency MPEG-TS (.ts) segments and an atomic HLS playlist (index.m3u8).

CPU & lifecycle safeguard:
- Consumes zero CPU when `enabled=False` (push_audio_chunk returns immediately).
- Handles RadioEngine pauses/stops cleanly without blocking the audio thread.
- Cleans up expired and orphaned segments automatically.
"""

import logging
import os
import queue
import threading
from collections import deque
from pathlib import Path
from typing import Deque, Optional, Tuple

import av
import numpy as np

logger = logging.getLogger(__name__)

SAMPLE_RATE = 44100
CHANNELS = 2


class HLSStreamer:
    """Thread-based low-latency HLS (.m3u8 + .ts) segmenter."""

    def __init__(self, output_dir: str = "/tmp/cloud_radio_hls"):
        self.output_dir = Path(output_dir)
        self.enabled: bool = False
        self.bitrate: int = 128
        self.segment_duration: int = 2
        self.playlist_size: int = 5

        self._queue: queue.Queue = queue.Queue(maxsize=200)
        self._running: bool = False
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.Lock()
        self._seq: int = 0
        self._segments: Deque[Tuple[int, str, float]] = deque()

    def is_active(self) -> bool:
        """Return True if HLS is enabled and worker thread is running."""
        return bool(self.enabled and self._running)

    def update_settings(self, config: dict):
        """Update HLS configuration and start/stop the worker accordingly."""
        with self._lock:
            new_enabled = bool(config.get("hls_enabled", self.enabled))
            self.bitrate = max(32, min(320, int(config.get("hls_bitrate", self.bitrate) or 128)))
            self.segment_duration = max(1, min(10, int(config.get("hls_segment_duration", self.segment_duration) or 2)))
            self.playlist_size = max(3, min(15, int(config.get("hls_playlist_size", self.playlist_size) or 5)))

        if new_enabled and not self._running:
            self.enabled = True
            self.start()
        elif not new_enabled and (self._running or self.enabled):
            self.enabled = False
            self.stop()

    def start(self):
        """Start the dedicated HLS encoding thread."""
        with self._lock:
            if self._running:
                return
            self.enabled = True
            self.output_dir.mkdir(parents=True, exist_ok=True)
            self._running = True
            self._thread = threading.Thread(target=self._worker_loop, daemon=True, name="hls-streamer")
            self._thread.start()
            logger.info(
                f"HLS streamer started (dir={self.output_dir}, bitrate={self.bitrate}k, seg={self.segment_duration}s)"
            )

    def stop(self):
        """Stop the HLS worker thread and remove orphaned segments/playlist."""
        with self._lock:
            self.enabled = False
            self._running = False
            thread = self._thread
            self._thread = None

        if thread and thread.is_alive() and threading.current_thread() is not thread:
            thread.join(timeout=3.0)

        self._drain_queue()
        self._cleanup_all_files()
        logger.info("HLS streamer stopped and cleaned up")

    def push_audio_chunk(self, chunk: np.ndarray):
        """Non-blocking push of interleaved S16LE stereo PCM chunk.

        Returns immediately with zero work when `enabled` is False.
        """
        if not self.enabled or not self._running:
            return
        if self._queue.full():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
        try:
            self._queue.put_nowait(chunk)
        except queue.Full:
            pass

    def _drain_queue(self):
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

    def _cleanup_all_files(self):
        self._segments.clear()
        if not self.output_dir.exists():
            return
        for item in self.output_dir.iterdir():
            if item.is_file() and (item.suffix in (".ts", ".m3u8", ".tmp")):
                try:
                    item.unlink()
                except OSError:
                    pass

    def _write_playlist_atomic(self):
        if not self._segments:
            return
        first_seq = self._segments[0][0]
        target_dur = max(self.segment_duration, int(round(max(d for _, _, d in self._segments))))
        lines = [
            "#EXTM3U",
            "#EXT-X-VERSION:3",
            f"#EXT-X-TARGETDURATION:{target_dur}",
            f"#EXT-X-MEDIA-SEQUENCE:{first_seq}",
        ]
        for _, seg_name, dur in self._segments:
            lines.append(f"#EXTINF:{dur:.3f},")
            lines.append(seg_name)

        playlist_path = self.output_dir / "index.m3u8"
        tmp_path = self.output_dir / "index.m3u8.tmp"
        tmp_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.replace(tmp_path, playlist_path)

    def _encode_segment(self, pcm_chunks: list[np.ndarray]) -> Optional[Tuple[str, float]]:
        if not pcm_chunks:
            return None
        combined = np.concatenate(pcm_chunks)
        total_frames = len(combined) // CHANNELS
        if total_frames <= 0:
            return None
        duration_sec = total_frames / float(SAMPLE_RATE)

        seq = self._seq
        self._seq += 1
        seg_name = f"seg_{seq:06d}.ts"
        seg_path = self.output_dir / seg_name
        tmp_path = self.output_dir / f"{seg_name}.tmp"

        container = av.open(str(tmp_path), mode="w", format="mpegts")
        try:
            stream = container.add_stream("aac", rate=SAMPLE_RATE)
            stream.bit_rate = self.bitrate * 1000
            resampler = av.AudioResampler(
                format=stream.codec_context.format,
                layout="stereo",
                rate=SAMPLE_RATE,
            )

            frame_size = 1024 * CHANNELS
            for i in range(0, len(combined), frame_size):
                slice_arr = combined[i : i + frame_size]
                flt = (slice_arr.astype(np.float32) / 32768.0).reshape(1, -1)
                frame = av.AudioFrame.from_ndarray(flt, format="flt", layout="stereo")
                frame.sample_rate = SAMPLE_RATE
                for r_frame in resampler.resample(frame):
                    for packet in stream.encode(r_frame):
                        container.mux(packet)

            for packet in stream.encode(None):
                container.mux(packet)
        finally:
            container.close()

        os.replace(tmp_path, seg_path)
        self._segments.append((seq, seg_name, duration_sec))

        while len(self._segments) > self.playlist_size:
            _, old_name, _ = self._segments.popleft()
            old_path = self.output_dir / old_name
            try:
                if old_path.exists():
                    old_path.unlink()
            except OSError:
                pass

        self._write_playlist_atomic()
        return seg_name, duration_sec

    def _worker_loop(self):
        target_samples = SAMPLE_RATE * CHANNELS * self.segment_duration
        buf: list[np.ndarray] = []
        buf_samples = 0

        while self._running:
            try:
                chunk = self._queue.get(timeout=0.5)
            except queue.Empty:
                # Engine paused/stopped: keep waiting cleanly without dropping state
                continue

            buf.append(chunk)
            buf_samples += len(chunk)

            if buf_samples >= target_samples:
                try:
                    self._encode_segment(buf)
                except Exception as e:
                    logger.error(f"HLS segment encoding error: {e}")
                finally:
                    buf = []
                    buf_samples = 0

        # Flush any remaining buffered audio if still enabled (skip if stopping)
        buf.clear()

    def get_status(self) -> dict:
        """Return HLS runtime and configuration status."""
        return {
            "hls_enabled": self.enabled,
            "active": self.is_active(),
            "hls_bitrate": self.bitrate,
            "hls_segment_duration": self.segment_duration,
            "segments_count": len(self._segments),
            "playlist_url": "/api/stream/hls/index.m3u8",
        }


_hls_streamers: dict[int, HLSStreamer] = {}


def get_hls_streamer(station_id: int = 1) -> HLSStreamer:
    """Return the HLSStreamer instance for a given station_id."""
    if station_id not in _hls_streamers:
        output_dir = f"/tmp/cloud_radio_hls/{station_id}"
        _hls_streamers[station_id] = HLSStreamer(output_dir=output_dir)
    return _hls_streamers[station_id]
