"""
RadioEngine - PyAV-based audio engine for Cloud Radio ALOM.

Inspired by ALOM, this engine handles:
- Continuous playback with crossfading
- Queue management
- Volume control and normalization
- Metadata extraction
- VU level monitoring
- Cart wall / jingle overlay playback
- Browser microphone (ducking via volume)
- Scheduler events

Architecture:
  All audio sources are decoded via PyAV (in-process FFmpeg bindings) → PCM.
  Python (numpy) mixes all sources and streams PCM to browsers via WebSocket.
  The browser plays the mixed PCM using Web Audio API (AudioWorklet).

Pipeline:
  Music:    PyAVPlayer → PCM → numpy mixing
  Carts:    PyAVPlayer → PCM → numpy mixing
  MIC:      Browser PCM via WebSocket → buffer → numpy mixing
  Crossfade: Two PyAVPlayers with numpy fade in/out
  Ducking:  When MIC active, music volume is lowered to 20%.
"""

import os
import json
import time
import uuid
import math
import struct
import logging
import threading
import asyncio
import queue as queue_module
from pathlib import Path
from datetime import datetime, timezone
from typing import Optional, List, Callable, Dict, Any, Tuple
from dataclasses import dataclass, field, asdict

import numpy as np
import av
import redis

from app.config import settings
from app.models.schemas import TrackStatus, PlaybackState, QueueItem
from app.engine.dsp_processor import get_dsp_chain
from app.services.playback_logger import get_playback_logger
from app.services.icecast_client import IcecastClient
from app.engine.dtmf_manager import DTMFManager
from app.engine.audio_line_input import AudioLineInput

logger = logging.getLogger(__name__)

# Audio constants
SAMPLE_RATE = 44100
CHANNELS = 2
SAMPLE_WIDTH = 2  # 16-bit = 2 bytes
FRAME_SIZE = SAMPLE_WIDTH * CHANNELS  # 4 bytes per frame (stereo 16-bit)
CHUNK_FRAMES = 1024  # frames per chunk
CHUNK_SIZE = CHUNK_FRAMES * FRAME_SIZE  # bytes per chunk (~4096 bytes)
CHUNK_DURATION = CHUNK_FRAMES / SAMPLE_RATE  # ~23ms per chunk


@dataclass
class TrackData:
    """Internal track data with metadata."""
    id: str
    filename: str
    artist: str = "Unknown Artist"
    title: str = "Unknown Title"
    album: str = ""
    duration: float = 0.0
    is_scheduled: bool = False
    voice_track_id: Optional[str] = None
    vt_filename: Optional[str] = None
    vt_intro_overlap: float = 0.0
    vt_outro_overlap: float = 0.0
    integrated_lufs: Optional[float] = None
    # Royalty / extended metadata
    isrc: str = ""
    composer: str = ""
    publisher: str = ""
    file_extension: str = ""
    file_type: str = "Music"
    # Cue points (milliseconds)
    cue_in_ms: int = 0
    intro_ms: int = 0
    mix_out_ms: int = -1
    cue_out_ms: int = -1
    playback_level: float = 1.0
    # FileType playback rules
    color_hex: str = "#FFFFFF"
    amp_db: float = 0.0
    fade_in_ms: int = -1
    fade_out_ms: int = -1
    mix_point_ms: int = -1
    do_not_send_title: bool = False
    do_not_update_playcount: bool = False
    treat_as_voice: bool = False
    segue: Optional[Dict[str, Any]] = None


def _track_from_dict(data: Dict[str, Any]) -> TrackData:
    """Build a TrackData instance from a Redis/local-queue dict, preserving cue points."""
    return TrackData(
        id=data.get("id", ""),
        filename=data.get("filename", ""),
        artist=data.get("artist", "Unknown"),
        title=data.get("title", "Unknown"),
        album=data.get("album", ""),
        duration=data.get("duration", 0.0),
        is_scheduled=data.get("is_scheduled", False),
        voice_track_id=data.get("voice_track_id"),
        vt_filename=data.get("vt_filename"),
        vt_intro_overlap=data.get("vt_intro_overlap", 0.0),
        vt_outro_overlap=data.get("vt_outro_overlap", 0.0),
        integrated_lufs=data.get("integrated_lufs"),
        file_type=data.get("file_type", "Music"),
        cue_in_ms=int(data.get("cue_in_ms", 0) or 0),
        intro_ms=int(data.get("intro_ms", 0) or 0),
        mix_out_ms=int(data.get("mix_out_ms", -1) if data.get("mix_out_ms") is not None else -1),
        cue_out_ms=int(data.get("cue_out_ms", -1) if data.get("cue_out_ms") is not None else -1),
        segue=data.get("segue"),
    )


def _track_to_dict(track: TrackData) -> Dict[str, Any]:
    """Serialize a TrackData instance for Redis local queue persistence."""
    return {
        "id": getattr(track, "id", ""),
        "filename": getattr(track, "filename", ""),
        "artist": getattr(track, "artist", "Unknown"),
        "title": getattr(track, "title", "Unknown"),
        "album": getattr(track, "album", ""),
        "duration": getattr(track, "duration", 0.0),
        "is_scheduled": getattr(track, "is_scheduled", False),
        "voice_track_id": getattr(track, "voice_track_id", None),
        "vt_filename": getattr(track, "vt_filename", None),
        "vt_intro_overlap": getattr(track, "vt_intro_overlap", 0.0),
        "vt_outro_overlap": getattr(track, "vt_outro_overlap", 0.0),
        "integrated_lufs": getattr(track, "integrated_lufs", None),
        "file_type": getattr(track, "file_type", "Music"),
        "cue_in_ms": int(getattr(track, "cue_in_ms", 0) or 0),
        "intro_ms": int(getattr(track, "intro_ms", 0) or 0),
        "mix_out_ms": int(getattr(track, "mix_out_ms", -1)),
        "cue_out_ms": int(getattr(track, "cue_out_ms", -1)),
        "segue": getattr(track, "segue", None),
    }


class PyAVPlayer:
    """
    Audio player using PyAV (in-process FFmpeg bindings).
    Decodes audio frames directly into numpy arrays without subprocess piping.
    
    Uses demux() + manual decode instead of decode() to avoid premature
    stream termination issues with certain MP3 files.
    """

    def __init__(self, filepath: str, volume: float = 1.0, seek_position: float = 0.0):
        self.filepath = filepath
        self.volume = volume
        self.seek_position = seek_position
        self._container: Optional[av.container.InputContainer] = None
        self._stream: Optional[av.audio.stream.AudioStream] = None
        self._stream_idx: Optional[int] = None
        self._codec_ctx: Optional[av.CodecContext] = None
        self._resampler: Optional[av.audio.resampler.AudioResampler] = None
        self._running = False
        self._eos = False  # End of stream
        self._duration: float = 0.0
        self._position: float = 0.0
        self._lock = threading.RLock()
        self._packet_iter = None
        self._file_obj = None  # Keep file object alive to prevent "read of closed file"
        self._decoder_flushed = False  # Whether we've flushed the decoder after EOS
        self._total_frames_decoded = 0
        self._total_packets_read = 0
        self._sample_buffer = np.array([], dtype=np.int16)

    def start(self):
        """Open the audio file with PyAV and prepare for decoding."""
        with self._lock:
            if self._running:
                return

            try:
                self._container, self._file_obj = _open_av_safe(self.filepath)

                # Find the first audio stream
                audio_stream = None
                audio_stream_idx = None
                for idx, stream in enumerate(self._container.streams):
                    if stream.type == 'audio':
                        audio_stream = stream
                        audio_stream_idx = idx
                        break

                if audio_stream is None or audio_stream_idx is None:
                    raise ValueError(f"No audio stream found in {self.filepath}")

                self._stream = audio_stream
                self._stream_idx = audio_stream_idx
                self._duration = float(audio_stream.duration * audio_stream.time_base) if audio_stream.duration else 0.0

                # Use the stream's own codec_context (already opened by PyAV)
                self._codec_ctx = audio_stream.codec_context

                # Create resampler to ensure consistent output format (S16LE, 44100Hz, stereo)
                self._resampler = av.audio.resampler.AudioResampler(
                    format='s16',
                    layout='stereo',
                    rate=SAMPLE_RATE,
                )

                # Seek if requested
                if self.seek_position > 0:
                    seek_pts = int(self.seek_position / audio_stream.time_base)
                    try:
                        self._container.seek(seek_pts, stream=audio_stream, backward=True, any_frame=False)
                    except Exception as e:
                        logger.warning(f"Precise seek failed, falling back to any_frame: {e}")
                        self._container.seek(seek_pts, stream=audio_stream)
                    self._position = self.seek_position

                # Create packet iterator using demux (only audio packets)
                self._packet_iter = self._container.demux(audio_stream)
                self._running = True
                self._eos = False
                self._decoder_flushed = False
                self._total_frames_decoded = 0
                self._total_packets_read = 0
                self._sample_buffer = np.array([], dtype=np.int16)
                self._seek_aligned = (self.seek_position <= 0)

                logger.debug(
                    f"PyAVPlayer started: {self.filepath} "
                    f"(duration={self._duration:.1f}s, stream={audio_stream_idx})"
                )

            except Exception as e:
                logger.error(f"Failed to open {self.filepath} with PyAV: {e}")
                self._running = False
                self._eos = True

    def _decode_packet(self, packet) -> list:
        """Decode a single packet into a list of audio frames."""
        frames = []
        try:
            # Decode the packet using the stream's codec context
            decoded_frames = self._codec_ctx.decode(packet)
            if decoded_frames:
                frames.extend(decoded_frames)
        except Exception as e:
            logger.warning(f"Packet decode error (continuing): {e}")
        return frames

    def _flush_decoder(self) -> list:
        """Flush the decoder to get any remaining frames."""
        frames = []
        try:
            # Send None to flush
            flushed = self._codec_ctx.decode(None)
            if flushed:
                frames.extend(flushed)
                logger.debug(f"Flushed {len(flushed)} remaining frames from decoder")
        except Exception as e:
            logger.debug(f"Decoder flush error: {e}")
        return frames

    def read_chunk(self) -> Optional[bytes]:
        """
        Read one chunk of PCM data by decoding frames until we have enough samples.
        Uses demux() for packet-level iteration + manual codec decode.
        Returns None if end of stream or error.
        """
        if not self._running or self._eos:
            return None

        try:
            accumulated = [self._sample_buffer] if len(self._sample_buffer) > 0 else []
            samples_needed = (CHUNK_FRAMES * CHANNELS) - len(self._sample_buffer)

            while samples_needed > 0:
                # Try to get next packet from demux
                packet = None
                try:
                    packet = next(self._packet_iter)
                    self._total_packets_read += 1
                except StopIteration:
                    # No more packets - flush decoder
                    if not self._decoder_flushed:
                        self._decoder_flushed = True
                        flushed_frames = self._flush_decoder()
                        for frame in flushed_frames:
                            resampled_frames = self._resampler.resample(frame)
                            for resampled in resampled_frames:
                                arr = resampled.to_ndarray()
                                arr = arr.transpose()
                                flat = arr.flatten()
                                accumulated.append(flat)
                                samples_needed -= len(flat)
                    break

                if packet is None:
                    continue

                # Skip non-audio packets (shouldn't happen with demux, but safety)
                if packet.stream.index != self._stream_idx:
                    continue

                # Decode the packet into audio frames
                frames = self._decode_packet(packet)
                self._total_frames_decoded += len(frames)

                for frame in frames:
                    if not getattr(self, "_seek_aligned", True):
                        frame_t = None
                        if frame.time is not None:
                            frame_t = float(frame.time)
                        elif frame.pts is not None and self._stream and self._stream.time_base:
                            frame_t = float(frame.pts * self._stream.time_base)
                        if frame_t is not None:
                            if frame_t + 0.05 < self.seek_position:
                                continue
                            self._seek_aligned = True

                    # Resample to our target format
                    resampled_frames = self._resampler.resample(frame)

                    for resampled in resampled_frames:
                        # Convert to numpy array
                        arr = resampled.to_ndarray()  # shape: (channels, nb_samples)

                        # Transpose from (channels, samples) to (samples, channels)
                        arr = arr.transpose()  # shape: (nb_samples, channels)

                        # Flatten to interleaved: L R L R L R ...
                        flat = arr.flatten()

                        accumulated.append(flat)
                        samples_needed -= len(flat)

            if not accumulated:
                self._eos = True
                self._cleanup()
                logger.debug(
                    f"PyAVPlayer EOS: {self.filepath} "
                    f"(packets={self._total_packets_read}, frames={self._total_frames_decoded})"
                )
                return None

            # Concatenate all accumulated frames
            if accumulated:
                all_samples = np.concatenate(accumulated)
            else:
                all_samples = np.array([], dtype=np.int16)

            # Take only what we need for one chunk
            chunk_samples = all_samples[:CHUNK_FRAMES * CHANNELS]
            
            # Save the rest for the next call
            self._sample_buffer = all_samples[CHUNK_FRAMES * CHANNELS:]

            # Pad with zeros if we got less than expected (last chunk)
            if len(chunk_samples) < CHUNK_FRAMES * CHANNELS:
                pad = np.zeros(CHUNK_FRAMES * CHANNELS - len(chunk_samples), dtype=np.int16)
                chunk_samples = np.concatenate([chunk_samples, pad])
                self._eos = True
                logger.debug(
                    f"PyAVPlayer last chunk (partial): {len(chunk_samples)} samples "
                    f"(packets={self._total_packets_read}, frames={self._total_frames_decoded})"
                )

            # Update position based on PTS if available, otherwise estimate
            self._position += CHUNK_DURATION

            # Apply volume
            if self.volume != 1.0:
                chunk_samples = chunk_samples.astype(np.float32)
                chunk_samples *= self.volume
                chunk_samples = np.clip(chunk_samples, -32768, 32767).astype(np.int16)

            return chunk_samples.tobytes()

        except Exception as e:
            logger.error(f"PyAVPlayer read error: {e}")
            self._eos = True
            self._cleanup()
            return None

    def stop(self):
        """Stop and close the PyAV container."""
        with self._lock:
            self._cleanup()

    def _cleanup(self):
        """Internal cleanup."""
        self._running = False
        self._eos = True
        self._frame_iter = None
        if self._resampler:
            try:
                self._resampler = None
            except Exception:
                pass
        if self._container:
            try:
                self._container.close()
            except Exception:
                pass
            self._container = None
        if self._file_obj:
            try:
                self._file_obj.close()
            except Exception:
                pass
            self._file_obj = None

    def is_running(self) -> bool:
        return self._running and not self._eos

    def is_eos(self) -> bool:
        return self._eos

    def get_position(self) -> float:
        return self._position

    def set_volume(self, vol: float):
        self.volume = max(0.0, min(1.0, vol))


def _open_av_safe(filepath: str):
    """Open an AV file handling non-UTF8 paths.
    Returns (container, file_object) - caller must keep file_object alive."""
    # PyAV's av.open() can fail with non-UTF8 paths.
    # We open via file object to avoid encoding issues entirely.
    # Strategy: try multiple encodings to convert the string path to filesystem bytes.
    # On Linux, filenames are bytes. If the string has non-UTF8 chars (e.g. stored
    # in DB with wrong encoding), we try to recover by:
    # 1. Encoding the corrupt string as latin-1 (accepts all bytes 0x00-0xFF)
    # 2. Decoding those bytes as UTF-8 (the actual filesystem encoding)
    # This fixes the common case where a latin-1 encoded path was stored as UTF-8.
    errors = []
    for encode_fn in [
        lambda p: os.fsencode(p),
        lambda p: p.encode('utf-8', errors='surrogateescape'),
        lambda p: p.encode('latin-1'),
        # Try to fix double-encoding: the path was stored as latin-1 bytes
        # but the filesystem has it as UTF-8. Convert latin-1 bytes back to
        # the original UTF-8 bytes.
        lambda p: p.encode('latin-1').decode('utf-8').encode('utf-8'),
        # Last resort: try to find the file by scanning the directory
        # using os.listdir with bytes paths
        lambda p: _find_file_bytes(p),
    ]:
        try:
            fs_path = encode_fn(filepath)
            if fs_path is None:
                continue
            f = open(fs_path, 'rb')
            # Try multiple metadata encodings to handle Latin-1 ID3/MP4 tags
            for meta_encoding in ['utf-8', 'latin-1']:
                try:
                    f.seek(0)
                    container = av.open(f, metadata_encoding=meta_encoding)
                    return container, f
                except UnicodeError:
                    continue  # try next encoding
                except Exception:
                    raise    # re-raise for outer path-encoding loop
            f.close()
        except Exception as e:
            errors.append(str(e))
            continue

    # If we get here, all encodings failed
    logger.error(f"Failed to open '{filepath}' via file object. Errors: {'; '.join(errors)}")
    raise IOError(f"Cannot open audio file: {filepath}")


def _find_file_bytes(filepath: str) -> Optional[bytes]:
    """Try to find a file by scanning its parent directory using os.listdir with bytes.
    This handles the case where the filename has encoding issues.
    Returns filesystem bytes path if found, None otherwise."""
    try:
        # Get the parent directory as bytes
        parent_str = os.path.dirname(filepath)
        try:
            parent_bytes = os.fsencode(parent_str)
        except Exception:
            parent_bytes = parent_str.encode('latin-1')

        # Get the filename (basename) as bytes
        name_str = os.path.basename(filepath)
        try:
            name_bytes = os.fsencode(name_str)
        except Exception:
            name_bytes = name_str.encode('latin-1')

        # Get the stem (without extension) for matching
        stem_str = os.path.splitext(name_str)[0]
        try:
            stem_bytes = os.fsencode(stem_str)
        except Exception:
            stem_bytes = stem_str.encode('latin-1')

        # List directory entries as bytes
        try:
            entries = os.listdir(parent_bytes)
        except Exception:
            entries = os.listdir(parent_str)

        for entry in entries:
            if isinstance(entry, str):
                entry_bytes = os.fsencode(entry)
            else:
                entry_bytes = entry

            entry_stem = os.path.splitext(entry_bytes)[0]

            # Compare stems
            if entry_stem == stem_bytes:
                return os.path.join(parent_bytes, entry_bytes)

            # Also try comparing with 'replace' errors
            try:
                stem_decoded = stem_bytes.decode('utf-8', errors='replace')
                entry_decoded = entry_stem.decode('utf-8', errors='replace')
                if stem_decoded == entry_decoded:
                    return os.path.join(parent_bytes, entry_bytes)
            except Exception:
                pass

        return None
    except Exception as e:
        logger.debug(f"_find_file_bytes failed for {filepath}: {e}")
        return None














def get_audio_duration(filepath: str) -> float:
    """Get duration of an audio file using PyAV."""
    f = None
    container = None
    try:
        container, f = _open_av_safe(filepath)
        if container.streams.audio:
            stream = container.streams.audio[0]
            if stream.duration and stream.time_base:
                duration = float(stream.duration * stream.time_base)
            elif container.duration:
                duration = float(container.duration / av.time_base)
            else:
                duration = 0.0
            if duration > 0.0:
                container.close()
                container = None
                f.close()
                f = None
                return duration
        container.close()
        container = None
        f.close()
        f = None
    except Exception as e:
        logger.warning(f"Could not get duration for {filepath}: {e}")
    finally:
        if container:
            try: container.close()
            except: pass
        if f:
            try: f.close()
            except: pass
    return 0.0


def extract_metadata_pyav(filepath: str) -> Dict[str, str]:
    """Extract full metadata from audio file using PyAV + Mutagen.
    
    Returns a dict with keys: artist, title, album, isrc, composer, publisher.
    Uses Mutagen for richer tag support (ID3, Vorbis, APE) when available,
    falls back to PyAV metadata.
    """
    result = {
        "artist": "Unknown Artist",
        "title": "Unknown Title",
        "album": "",
        "isrc": "",
        "composer": "",
        "publisher": "",
    }
    
    # Try Mutagen first (richer tag support)
    try:
        import mutagen
        from mutagen import File as MutagenFile
        mfile = MutagenFile(filepath)
        if mfile is not None:
            tags = mfile.tags if hasattr(mfile, 'tags') else {}
            if tags:
                # ID3 tags (MP3)
                if hasattr(tags, 'get'):
                    result["title"] = str(tags.get('TIT2', tags.get('title', result["title"])))
                    result["artist"] = str(tags.get('TPE1', tags.get('artist', result["artist"])))
                    result["album"] = str(tags.get('TALB', tags.get('album', result["album"])))
                    result["isrc"] = str(tags.get('TSRC', tags.get('isrc', result["isrc"])))
                    result["composer"] = str(tags.get('TCOM', tags.get('composer', result["composer"])))
                    result["publisher"] = str(tags.get('TPUB', tags.get('publisher', result["publisher"])))
                # Vorbis tags (OGG, FLAC)
                elif isinstance(tags, dict):
                    for key in ("title", "artist", "album", "isrc", "composer", "publisher"):
                        val = tags.get(key)
                        if val:
                            result[key] = str(val[0]) if isinstance(val, list) else str(val)
            
            # Clean up mutagen objects to plain strings
            for key in result:
                val = result[key]
                if hasattr(val, 'text'):
                    result[key] = str(val.text[0]) if val.text else ""
                elif not isinstance(val, str):
                    result[key] = str(val)
            
            # Sanitize all string values to ensure valid UTF-8 for DB storage
            for key in result:
                val = result[key]
                if not isinstance(val, str):
                    val = str(val)
                # Remove null bytes first (PostgreSQL cannot store \x00 in UTF8 columns)
                val = val.replace('\x00', '')
                # Ensure valid UTF-8 encoding (replace any invalid sequences)
                val = val.encode('utf-8', errors='replace').decode('utf-8')
                # Remove non-printable control characters (keep newline, tab, carriage return)
                val = ''.join(c if c.isprintable() or c in '\n\r\t' else '' for c in val)
                result[key] = val.strip()
            
            return result
    except ImportError:
        logger.debug("Mutagen not available, falling back to PyAV metadata")
    except Exception as e:
        logger.debug(f"Mutagen extraction failed for {filepath}: {e}")
    
    # Fallback: PyAV metadata
    f = None
    container = None
    try:
        container, f = _open_av_safe(filepath)
        metadata = container.metadata
        if metadata.get('artist'):
            result["artist"] = metadata.get('artist', result["artist"])
        if metadata.get('title'):
            result["title"] = metadata.get('title', result["title"])
        if metadata.get('album'):
            result["album"] = metadata.get('album', result["album"])
        # Check stream metadata too
        for stream in container.streams:
            if stream.type == 'audio':
                sm = stream.metadata
                if sm.get('artist'):
                    result["artist"] = sm.get('artist')
                if sm.get('title'):
                    result["title"] = sm.get('title')
                if sm.get('album'):
                    result["album"] = sm.get('album')
                break
        container.close()
        container = None
        f.close()
        f = None
    except Exception as e:
        logger.warning(f"Could not extract metadata for {filepath}: {e}")
    finally:
        if container:
            try: container.close()
            except: pass
        if f:
            try: f.close()
            except: pass
    
    return result




class RadioEngine:
    """
    Core audio engine using PyAV for decoding + numpy for mixing.

    Architecture:
      - Music: PyAVPlayer reads current track, sends PCM chunks
      - Crossfade: Two PyAVPlayers (current + next) with numpy fade ramps
      - Carts: Separate PyAVPlayer per cart, mixed into main output
      - MIC: Browser PCM received via WebSocket, stored in buffer, mixed in
      - All mixed PCM is broadcast to all WebSocket audio clients
    """

    def __init__(self, station_id: int = 1):
        self.station_id: int = station_id
        self.queue_key: str = f"station:{station_id}:queue"
        self.status_channel: str = f"station:{station_id}:status"
        self.local_queue_key: str = f"station:{station_id}:local_queue"
        self._queue: List[TrackData] = []
        self._current_index: int = -1
        # Try to load volume from Redis first, fall back to config default
        self._volume: float = settings.default_volume
        try:
            redis_vol = redis.Redis(
                host=settings.redis_host,
                port=settings.redis_port,
                decode_responses=True
            ).get(f"station:{station_id}:engine_volume")
            if redis_vol is None and station_id == 1:
                redis_vol = redis.Redis(
                    host=settings.redis_host,
                    port=settings.redis_port,
                    decode_responses=True
                ).get("engine_volume")
            if redis_vol is not None:
                self._volume = max(0.0, min(1.0, float(redis_vol)))
        except Exception:
            pass
        self._state: PlaybackState = PlaybackState.stopped
        self._position: float = 0.0
        self._duration: float = 0.0
        self._vu_level: float = -60.0
        self._lock = threading.RLock()
        self._play_start_time: float = 0.0  # time.monotonic() when current track started
        
        self.icecast_client = IcecastClient()
        
        # Redis sync client for fast Pub/Sub in audio thread
        try:
            self.redis_sync = redis.Redis(
                host=settings.redis_host, 
                port=settings.redis_port, 
                decode_responses=True
            )
        except Exception as e:
            logger.error(f"Failed to connect to Redis from RadioEngine: {e}")
            self.redis_sync = None


        # Status callbacks (for WebSocket broadcast)
        self._status_callbacks: List[Callable[[TrackStatus], None]] = []

        # Audio data callbacks (for WebSocket streaming to browser)
        self._audio_callbacks: List[Callable[[bytes, bool], None]] = []

        # PyAV players
        self._music_player: Optional[PyAVPlayer] = None
        self._next_player: Optional[PyAVPlayer] = None  # For crossfade

        # Audio streaming
        self._audio_streaming = False
        self._audio_stream_thread: Optional[threading.Thread] = None

        # Crossfade settings
        self._cf_enabled: bool = True
        self._cf_fade_in_ms: int = settings.crossfade_fade_in_ms
        self._cf_fade_out_ms: int = settings.crossfade_fade_out_ms
        self._cf_mix_point_ms: int = settings.crossfade_mix_ms
        self._cf_trigger_mix_at_db: float = -14.0
        self._cf_start_fade_out_on_mix: bool = True

        # Crossfade state
        self._crossfading = False
        self._crossfade_progress: float = 0.0  # 0.0 to 1.0
        self._crossfade_monitor_running = False
        self._crossfade_monitor_thread: Optional[threading.Thread] = None

        # Cart/jingle overlay players (store player and metadata)
        self._cart_players: Dict[str, Dict[str, Any]] = {}
        self._cart_buffers: Dict[str, queue_module.Queue] = {}
        
        # TTS announcement state
        self._tts_players: Dict[str, Dict[str, Any]] = {}
        self._tts_active: bool = False
        self._tts_bed_player: Optional[PyAVPlayer] = None
        self._tts_original_volume: float = 1.0

        # Microphone state
        self._mic_active = False
        self._mic_buffer: queue_module.Queue = queue_module.Queue(maxsize=8)
        self._mic_raw_buffer = bytearray()
        self._original_volume = self._volume
        
        # Microphone settings
        self._mic_enabled: bool = True
        self._mic_ducking_level: float = 0.2
        self._mic_amplifier: float = 1.0
        self._mic_bed_enabled: bool = False
        self._mic_bed_filename: Optional[str] = None
        self._mic_bed_volume: float = 0.25
        self._mic_bed_fade_out_ms: int = 800
        self._mic_bed_player: Optional[PyAVPlayer] = None
        self._mic_bed_fading_out: bool = False
        self._mic_bed_current_vol: float = 0.0
        self._mic_bed_fade_step: float = 0.0

        # Auto Intro settings
        self._auto_intro_settings: Dict[str, Any] = {
            "enabled": False,
            "sweeper_category": "Jingle",
            "duck_volume": 0.35,
            "min_intro_ms": 3000,
            "safety_margin_ms": 200,
        }
        self._auto_intro_timer: Optional[threading.Timer] = None

        # Seek guard: prevents _get_music_chunk from advancing track during seek
        self._seeking: bool = False
        
        # Voice Track state
        self._vt_player: Optional[PyAVPlayer] = None
        self._vt_ducking_level: float = 0.2
        self._vt_active: bool = False
        self._vt_triggered: bool = False

        # Main event loop (captured from uvicorn for scheduling async tasks from audio thread)
        self._main_loop: Optional[asyncio.AbstractEventLoop] = None

        # Silence detector state
        self._sd_enabled: bool = False
        self._sd_length_sec: int = 120
        self._sd_threshold_db: float = -70.0
        self._sd_action: str = "play_next_track"  # play_next_track, repeat_playlist, load_auxiliary_playlist
        self._sd_aux_playlist_id: Optional[str] = None
        self._sd_always_load_aux_if_empty: bool = False
        self._sd_shuffle_aux_before_insert: bool = False
        self._sd_silence_chunks: int = 0  # consecutive chunks below threshold
        self._sd_triggered: bool = False  # prevent re-triggering
        self._sd_chunks_needed: int = 0  # pre-calculated

        # Current playback log ID (for reporting)
        self._current_log_id: Optional[str] = None

        # LUFS normalization gain for current track
        self._current_track_linear_gain: float = 1.0

        # ─── DTMF Manager ────────────────────────────────────────────────
        # Orquestador de detección de tonos DTMF.
        # Se inicializa pero no arranca automáticamente — el scheduler
        # lo activa cuando hay eventos de tipo "dtmf" configurados.
        self.dtmf_manager: Optional[DTMFManager] = None

        # ─── Relay Mode (Network Relay) ──────────────────────────────────
        self.engine_state: str = "LOCAL_MODE" # LOCAL_MODE, GLOBAL_RELAY, GLOBAL_FALLBACK, EVENT_RELAY
        self._relay_mode: str = "NONE" # NONE, GLOBAL, EVENT
        self._relay_status: str = "INACTIVE"
        self._relay_line_input: Optional[AudioLineInput] = None
        self._relay_url: Optional[str] = None
        self._relay_control_queue: queue_module.Queue = queue_module.Queue()

        # Estados de fade para conmutación relay ↔ local:
        #   "idle"               → Sin transición activa
        #   "fading_out_relay"   → Relay bajando volumen, local subiendo
        #   "playing_local"      → Solo audio local reproduciéndose
        #   "fading_in_relay"    → Local bajando volumen, relay subiendo
        self._relay_fade_state: str = "idle"

        # Progreso del crossfade (0.0 = inicio, 1.0 = fin)
        self._relay_fade_progress: float = 0.0

        # Duración del crossfade en chunks (~23ms cada uno)
        # 300ms / 23ms ≈ 13 chunks
        self._relay_crossfade_chunks: int = max(1, int(0.300 / CHUNK_DURATION))

        # Contador de chunks para la transición actual
        self._relay_fade_chunk_count: int = 0

        # Ganancia acumulada para el fade (se aplica en _get_music_chunk)
        self._relay_fade_gain: float = 1.0

        # Start the audio streaming thread
        self._start_audio_streaming()

        logger.info("RadioEngine initialized with PyAV backend")

    # ─── Audio Streaming (mixer → WebSocket) ──────────────────

    def on_audio_data(self, callback: Callable[[bytes, bool], None]):
        """Register a callback for raw PCM audio data (S16LE 44100Hz stereo) and commands."""
        self._audio_callbacks.append(callback)

    def save_local_queue(self):
        """Save the local in-memory queue and current index to Redis."""
        if not self.redis_sync: return
        try:
            import json
            data = {
                "current_index": self._current_index,
                "queue": [_track_to_dict(track) for track in self._queue],
            }
            self.redis_sync.set("radio_local_queue", json.dumps(data))
        except Exception as e:
            logger.error(f"Error saving local queue to Redis: {e}")

    def load_local_queue(self):
        """Load the local in-memory queue and current index from Redis."""
        if not self.redis_sync: return
        try:
            import json
            data_str = self.redis_sync.get("radio_local_queue")
            if data_str:
                data = json.loads(data_str)
                with self._lock:
                    self._queue.clear()
                    for t in data.get("queue", []):
                        self._queue.append(_track_from_dict(t))
                    self._current_index = data.get("current_index", -1)

                    # Sanity check: verify that referenced Voice Track files exist on disk.
                    # If a VT file is missing (e.g. deleted manually or lost in volume), 
                    # gracefully remove the VT reference so the engine doesn't get stuck
                    # waiting for a VT that will never play.
                    vt_dir = Path(settings.audio_dir) / "voice_tracks"
                    for track in self._queue:
                        if track.vt_filename:
                            vt_path = vt_dir / track.vt_filename
                            if not vt_path.exists():
                                logger.warning(
                                    f"Voice track file missing on disk: {vt_path}. "
                                    f"Removing VT reference from '{track.title}' by {track.artist}"
                                )
                                track.voice_track_id = None
                                track.vt_filename = None
                                track.vt_intro_overlap = 0.0
                                track.vt_outro_overlap = 0.0

                logger.info(f"Loaded {len(self._queue)} local queue items from Redis")
        except Exception as e:
            logger.error(f"Error loading local queue from Redis: {e}")


    def remove_audio_callback(self, callback: Callable[[bytes, bool], None]):
        """Remove a previously registered audio data callback."""
        try:
            self._audio_callbacks.remove(callback)
        except ValueError:
            pass

    def _start_audio_streaming(self):
        """Start the background thread that mixes and broadcasts PCM audio."""
        if self._audio_streaming:
            return
        self._audio_streaming = True

        def _status_publisher_loop():
            """Publish 10Hz status updates to Redis off the critical audio thread."""
            while self._audio_streaming:
                try:
                    status_json = status_queue.get(timeout=0.5)
                    if self.redis_sync:
                        self.redis_sync.publish(self.status_channel, status_json)
                except queue_module.Empty:
                    continue
                except Exception:
                    pass

        status_queue: queue_module.Queue = queue_module.Queue(maxsize=1)
        publisher_thread = threading.Thread(
            target=_status_publisher_loop,
            daemon=True,
            name="status-publisher",
        )
        publisher_thread.start()

        def _stream_loop():
            logger.info("Audio streaming thread started (PyAV mixer)")
            import time
            next_chunk_time = time.perf_counter()
            self._underrun_count = 0
            self._last_chunk_ms = 0.0

            while self._audio_streaming:
                try:
                    chunk_start = time.perf_counter()
                    # Get PCM chunk from music player
                    music_chunk = self._get_music_chunk()

                    if music_chunk is None:
                        # No music playing - use silence
                        music_chunk = b'\x00' * CHUNK_SIZE

                    # Accurate sleep to maintain exactly 44.1kHz average rate
                    now = time.perf_counter()
                    sleep_time = next_chunk_time - now
                    if sleep_time > 0:
                        time.sleep(sleep_time)
                        next_chunk_time += CHUNK_DURATION
                    else:
                        # If we fall behind, catch up without sleeping
                        # But if we fall too far behind (>0.5s), reset the clock
                        if sleep_time < -0.5:
                            next_chunk_time = time.perf_counter() + CHUNK_DURATION
                        else:
                            next_chunk_time += CHUNK_DURATION

                    # Convert to numpy for mixing
                    mixed = np.frombuffer(music_chunk, dtype=np.int16).astype(np.float32)

                    # NOTE: Volume is already applied inside PyAVPlayer.read_chunk().
                    # Do NOT apply self._volume here again, or it gets applied twice
                    # (0.85 * 0.85 = 0.7225), making the audio sound quiet and distant.
                    # mixed *= self._volume  # REMOVED - double volume application

                    # Mix in carts if any
                    mixed = self._mix_carts(mixed)

                    # Mix in AUX 1 & AUX 2 decks
                    from app.engine.aux_player import get_aux_manager
                    mixed = get_aux_manager(self.station_id).mix_into(mixed)

                    # Mix in TTS announcement if active
                    if self._tts_active:
                        mixed = self._mix_tts(mixed)

                    # Mix in MIC Bed (looping background music / fade-out) if active
                    if self._mic_bed_player is not None:
                        mixed = self._mix_mic_bed(mixed)

                    # Mix in MIC if active
                    if self._mic_active:
                        mixed = self._mix_mic(mixed)

                    # Clip to 16-bit range
                    mixed = np.clip(mixed, -32768, 32767).astype(np.int16)

                    # Apply DSP effects chain (EQ, Compressor, AutoAmp, etc.)
                    # NOTE: DSP is applied BEFORE Voice Track mixing so the VT
                    # doesn't trigger the compressor/autoamp and cause distortion.
                    dsp_chain = get_dsp_chain(self.station_id)
                    mixed = dsp_chain.process(mixed)

                    # Mix in Voice Track if active (post-DSP, so VT doesn't distort)
                    if self._vt_active:
                        mixed = self._mix_voice_track(mixed)

                    if self.icecast_client.settings.get("broadcast_enabled"):
                        self.icecast_client.push_audio_chunk(mixed)

                    from app.services.encoder_manager import get_encoder_manager
                    from app.services.hls_streamer import get_hls_streamer
                    get_encoder_manager(self.station_id).push_audio_chunk(mixed)
                    get_hls_streamer(self.station_id).push_audio_chunk(mixed)

                    # Calculate Stereo VU + Clip + Momentary LUFS (post-DSP)
                    self._vu_level, self._vu_left, self._vu_right, self._clip_detected = self._calculate_stereo_vu(mixed)

                    # Check silence detector
                    self._check_silence(self._vu_level)

                    # Broadcast to all clients (Raw PCM)
                    self._broadcast_audio(mixed.tobytes())

                    # Publish status to Redis Pub/Sub at ~10Hz off-thread (drop-oldest if busy)
                    if getattr(self, '_publish_counter', 0) >= 4:
                        self._publish_counter = 0
                        if self.redis_sync:
                            try:
                                status_json = self.get_status().model_dump_json()
                                if status_queue.full():
                                    try:
                                        status_queue.get_nowait()
                                    except queue_module.Empty:
                                        pass
                                status_queue.put_nowait(status_json)
                            except Exception:
                                pass
                    else:
                        self._publish_counter = getattr(self, '_publish_counter', 0) + 1

                    self._last_chunk_ms = (time.perf_counter() - chunk_start) * 1000.0
                    if sleep_time < -CHUNK_DURATION:
                        self._underrun_count += 1

                except Exception as e:
                    logger.error(f"Audio stream error: {e}")
                    time.sleep(0.01)
                    next_chunk_time = time.perf_counter()

            logger.info("Audio streaming thread stopped")

        self._audio_stream_thread = threading.Thread(
            target=_stream_loop,
            daemon=True,
            name="audio-stream"
        )
        self._audio_stream_thread.start()

    def _get_music_chunk(self) -> Optional[bytes]:
        """
        Get the next PCM chunk from the music player (with crossfade support).

        Si relay_mode está activo, obtiene el chunk del relay_line_input
        en lugar del music_player. Aplica crossfade de conmutación
        (relay ↔ local) si hay una transición en curso.
        """
        with self._lock:
            # ─── RELAY MODE ──────────────────────────────────────────────
            self._process_relay_control_messages()

            if self.engine_state in ["GLOBAL_RELAY", "EVENT_RELAY"]:
                if self._relay_line_input is not None:
                    relay_chunk = self._relay_line_input.get_relay_chunk(timeout=0.005)

                    if relay_chunk is not None:
                        # Convert Float32 to bytes S16LE
                        chunk = self._float32_to_s16le(relay_chunk)
                        
                        # In a real implementation we would feed this through SilenceDetector here.
                        # Since we don't have the exact SilenceDetector code here, we check buffer empty.
                    else:
                        if self.engine_state == "GLOBAL_RELAY":
                            self.trigger_fallback(mode="GLOBAL")
                        elif self.engine_state == "EVENT_RELAY":
                            pass # Wait a bit or rely on FAILED from worker
                        
                        chunk = bytes(CHUNK_SIZE)
                else:
                    chunk = bytes(CHUNK_SIZE)

                if self._relay_fade_state != "idle":
                    chunk = self._apply_relay_fade(chunk)

                return chunk

            elif self.engine_state in ["LOCAL_MODE", "GLOBAL_FALLBACK"]:
                if self.engine_state == "GLOBAL_FALLBACK" and self._relay_line_input:
                    # Auto recovery
                    if self._relay_line_input.relay_buffer_size > 50:
                        logger.info("Relay buffer stabilized. Auto-recovering to GLOBAL_RELAY")
                        self.engine_state = "GLOBAL_RELAY"
                        self.relay_crossfade_to_relay()
                        self._broadcast_status()
                # ─── NORMAL MODE ─────────────────────────────────────────────
            if self._state != PlaybackState.playing:
                return None

            if not self._music_player or not self._music_player.is_running():
                pad_with_silence = False
                if getattr(self, '_vt_active', False) and getattr(self, '_vt_player', None) and self._vt_player.is_running():
                    pad_with_silence = True
                if self._crossfading and getattr(self, '_crossfade_progress', 0.0) < 1.0:
                    pad_with_silence = True
                    
                if pad_with_silence:
                    chunk = bytes(CHUNK_SIZE)
                else:
                    if self._crossfading:
                        self._finalize_crossfade()
                    elif self._queue and not self._seeking: # Only advance if queue is not empty and not seeking
                        self._on_track_end()
                    return None
            else:
                chunk = self._music_player.read_chunk()
                if chunk is None:
                    # Music ended
                    pad_with_silence = False
                    if getattr(self, '_vt_active', False) and getattr(self, '_vt_player', None) and self._vt_player.is_running():
                        pad_with_silence = True
                    if self._crossfading and getattr(self, '_crossfade_progress', 0.0) < 1.0:
                        pad_with_silence = True
                        
                    if pad_with_silence:
                        chunk = bytes(CHUNK_SIZE)
                    else:
                        if self._crossfading:
                            self._finalize_crossfade()
                        elif not self._seeking:  # Don't advance track if we're seeking
                            self._on_track_end()
                        return None

        # ─── LUFS Normalization Gain ──────────────────────────────────────
        # Apply per-track linear gain to normalize loudness to target LUFS.
        # This is applied BEFORE crossfade mixing so the fade ramps work
        # on the already-normalized audio.
        if self._current_track_linear_gain != 1.0:
            chunk_samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            chunk_samples *= self._current_track_linear_gain
            chunk_samples = np.clip(chunk_samples, -32768, 32767).astype(np.int16)
            chunk = chunk_samples.tobytes()

        # If crossfading, mix with next player
        if self._crossfading:
            if self._next_player and self._next_player.is_running():
                next_chunk = self._next_player.read_chunk()
                if next_chunk is not None:
                    # Apply fade ramps
                    current_data = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
                    next_data = np.frombuffer(next_chunk, dtype=np.int16).astype(np.float32)

                    fade_out = 1.0 - self._crossfade_progress
                    fade_in = self._crossfade_progress

                    current_data *= fade_out
                    next_data *= fade_in

                    mixed = current_data + next_data
                    mixed = np.clip(mixed, -32768, 32767).astype(np.int16)
                    chunk = mixed.tobytes()

                    # Advance crossfade progress
                    frames_per_chunk = CHUNK_SIZE // FRAME_SIZE
                    fade_duration_frames = int((self._cf_fade_in_ms / 1000.0) * SAMPLE_RATE)
                    if fade_duration_frames > 0:
                        self._crossfade_progress += frames_per_chunk / fade_duration_frames
                        self._crossfade_progress = min(self._crossfade_progress, 1.0)

                    # Check if crossfade is complete
                    if self._crossfade_progress >= 1.0:
                        self._finalize_crossfade()
                else:
                    # Next player ended during crossfade
                    self._finalize_crossfade()
            else:
                # Next player failed to start or died immediately. Abort crossfade.
                self._finalize_crossfade()

        return chunk

    # ─── Relay Mode ──────────────────────────────────────────────────────

    @property
    def relay_mode(self) -> bool:
        """Indica si el relay de audio remoto está activo."""
        return self._relay_mode

    @property
    def relay_url(self) -> Optional[str]:
        """URL del stream remoto actual."""
        return self._relay_url

    @property
    def relay_fade_state(self) -> str:
        """Estado actual del fade de conmutación relay ↔ local."""
        return self._relay_fade_state

    def set_relay_mode(self, mode: str):
        """
        Activa o desactiva el modo relay ("NONE", "GLOBAL", "EVENT").
        """
        with self._lock:
            if mode == self._relay_mode:
                return

            self._relay_mode = mode
            if mode == "NONE":
                self.engine_state = "LOCAL_MODE"
                self._relay_fade_gain = 1.0
                self._relay_fade_state = "idle"
                self._relay_fade_progress = 0.0
                self._relay_fade_chunk_count = 0
                if self._relay_line_input:
                    self._relay_line_input.stop()
                    self._relay_line_input = None
            else:
                self.engine_state = "GLOBAL_RELAY" if mode == "GLOBAL" else "EVENT_RELAY"
            logger.info(f"Relay mode set to {mode}")
            self._broadcast_status()

    def set_relay_url(self, url: str):
        """
        Establece la URL del stream remoto para el relay.

        Si el AudioLineInput ya existe, cambia la URL en caliente.
        Si no existe, lo crea.

        Args:
            url: URL del stream remoto
        """
        with self._lock:
            self._relay_url = url

            if self._relay_line_input is None:
                # Crear AudioLineInput con un detector DTMF compartido
                from app.engine.dtmf_detector import DTMFDetector
                detector = DTMFDetector()
                self._relay_line_input = AudioLineInput(
                    detector=detector,
                    on_match=self._on_dtmf_match,
                    control_queue=self._relay_control_queue,
                    mode=self._relay_mode
                )

            self._relay_line_input.set_url(url)
            logger.info(f"Relay URL establecida: {url}")

    def _process_relay_control_messages(self):
        try:
            while True:
                msg = self._relay_control_queue.get_nowait()
                if msg["type"] == "RELAY_STATUS":
                    self._relay_status = msg["status"]
                    if msg["status"] == "FAILED" and self._relay_mode == "EVENT":
                        self.abort_event_relay()
                    self._broadcast_status()
        except queue_module.Empty:
            pass

    def trigger_fallback(self, mode: str):
        if mode == "GLOBAL":
            logger.warning("Relay silence or underrun! Switching to GLOBAL_FALLBACK (Auto-DJ)")
            self.engine_state = "GLOBAL_FALLBACK"
            self.relay_crossfade_to_local()
            self._broadcast_status()
            # Note: AudioLineInput keeps trying to reconnect in background

    def abort_event_relay(self):
        logger.warning("EVENT_RELAY failed! Aborting and returning to LOCAL_MODE")
        self.engine_state = "LOCAL_MODE"
        self._relay_mode = "NONE"
        self._relay_status = "INACTIVE"
        if self._relay_line_input:
            self._relay_line_input.stop()
            self._relay_line_input = None
        
        self.relay_crossfade_to_local()
        # Skip to next local track
        self._on_track_end()
        self._broadcast_status()

    def _on_dtmf_match(self, event_id: str, sequence: str):
        """
        Callback interno cuando se detecta un match DTMF.

        Args:
            event_id: ID del evento del scheduler
            sequence: Secuencia DTMF detectada
        """
        logger.info(f"DTMF match: event_id={event_id}, sequence={sequence}")

        # Publicar en Redis Pub/Sub para que el scheduler lo procese
        if self.redis_sync:
            try:
                import json
                msg = json.dumps({
                    "type": "dtmf_match",
                    "event_id": event_id,
                    "sequence": sequence,
                    "timestamp": time.time(),
                })
                self.redis_sync.publish("radio_dtmf_events", msg)
            except Exception as e:
                logger.error(f"Error publicando DTMF match en Redis: {e}")

    def relay_crossfade_to_local(self):
        """
        Transición suave de relay → local.

        Inicia un crossfade de 300ms donde el relay baja su volumen
        y la música local sube. Al finalizar, desactiva el relay.
        """
        with self._lock:
            if self.engine_state == "LOCAL_MODE":
                logger.warning("No se puede hacer crossfade: relay no está activo")
                return

            logger.info("Iniciando crossfade: relay → local")
            self._relay_fade_state = "fading_out_relay"
            self._relay_fade_progress = 0.0
            self._relay_fade_chunk_count = 0

    def relay_crossfade_to_relay(self):
        """
        Transición suave de local → relay.

        Inicia un crossfade de 300ms donde la música local baja su volumen
        y el relay sube. Al finalizar, activa el relay.
        """
        with self._lock:
            if self.engine_state in ["GLOBAL_RELAY", "EVENT_RELAY"]:
                logger.warning("No se puede hacer crossfade: relay ya está activo")
                return

            logger.info("Iniciando crossfade: local → relay")
            self._relay_fade_state = "fading_in_relay"
            self._relay_fade_progress = 0.0
            self._relay_fade_chunk_count = 0

    def _apply_relay_fade(self, chunk: bytes) -> bytes:
        """
        Aplica la rampa de ganancia del crossfade de conmutación.

        Esta función se llama desde _get_music_chunk cuando relay_mode
        está activo y hay una transición en curso.

        Args:
            chunk: Chunk PCM S16LE a procesar

        Returns:
            Chunk con ganancia aplicada
        """
        samples = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        num_samples = len(samples)

        # Calcular cuántos samples intercalados quedan en esta transición
        remaining_chunks = self._relay_crossfade_chunks - self._relay_fade_chunk_count
        remaining_samples = remaining_chunks * (CHUNK_SIZE // 2)

        if remaining_samples <= 0:
            # La transición ha terminado
            self._finalize_relay_fade()
            return chunk

        # Crear rampa lineal para este chunk
        # Si fading_out_relay: ganancia va de 1.0 → 0.0
        # Si fading_in_relay: ganancia va de 0.0 → 1.0
        start_progress = self._relay_fade_progress
        end_progress = min(1.0, start_progress + (num_samples / remaining_samples))

        if self._relay_fade_state == "fading_out_relay":
            # Relay bajando: 1.0 → 0.0
            ramp = np.linspace(1.0 - start_progress, 1.0 - end_progress, num_samples)
        else:
            # Relay subiendo: 0.0 → 1.0
            ramp = np.linspace(start_progress, end_progress, num_samples)

        samples *= ramp
        self._relay_fade_progress = end_progress
        self._relay_fade_chunk_count += 1

        # Verificar si la transición ha terminado
        if self._relay_fade_progress >= 1.0:
            self._finalize_relay_fade()

        return np.clip(samples, -32768, 32767).astype(np.int16).tobytes()

    def _finalize_relay_fade(self):
        """
        Finaliza la transición de conmutación relay ↔ local.

        Dependiendo del estado actual:
          - fading_out_relay → playing_local (desactiva relay)
          - fading_in_relay → playing_relay (activa relay)
        """
        with self._lock:
            prev_state = self._relay_fade_state
            self._relay_fade_progress = 0.0
            self._relay_fade_chunk_count = 0

            if prev_state == "fading_out_relay":
                # Transición completa: relay → local
                self._relay_fade_state = "idle"
                self._relay_fade_gain = 1.0
                logger.info("Crossfade relay→local completado. Modo local activo.")

                # Limpiar buffer del relay para evitar reproducir audio viejo
                if self._relay_line_input:
                    self._relay_line_input.reset_relay_buffer()

            elif prev_state == "fading_in_relay":
                # Transición completa: local → relay
                self._relay_fade_state = "idle"
                self._relay_fade_gain = 1.0
                logger.info("Crossfade local→relay completado. Modo relay activo.")

            else:
                self._relay_fade_state = "idle"

    @staticmethod
    def _float32_to_s16le(float_chunk: np.ndarray) -> bytes:
        """
        Convierte un array Float32 (CHUNK_FRAMES, CHANNELS) a bytes S16LE.

        Args:
            float_chunk: Array numpy Float32 de forma (CHUNK_FRAMES, CHANNELS)

        Returns:
            Bytes PCM S16LE interleaved
        """
        # Aplanar a interleaved: L R L R L R ...
        interleaved = float_chunk.flatten()

        # Escalar de [-1.0, 1.0] a [-32768, 32767]
        s16 = np.clip(interleaved * 32768.0, -32768.0, 32767.0).astype(np.int16)

        return s16.tobytes()

    def _mix_carts(self, mixed: np.ndarray) -> np.ndarray:
        """Mix in any active cart/jingle audio and apply ducking/pausing."""
        with self._lock:
            dead_carts = []
            
            # Check if any active cart wants to pause the playlist
            should_pause_playlist = any(
                cart.get("pause_playlist", False) and cart["player"].is_running()
                for cart in self._cart_players.values()
            )
            
            if should_pause_playlist:
                # Mute the main playlist if paused by overlay
                mixed = np.zeros_like(mixed)
            else:
                # Apply the lowest ducking volume among active carts
                # with smooth fade in/out if fade_duration_ms is configured
                duck_volumes = []
                for cart in self._cart_players.values():
                    duck_target = cart.get("duck_volume")
                    if duck_target is None:
                        continue

                    player = cart["player"]
                    fade_ms = cart.get("fade_duration_ms", 0)
                    fade_start = cart.get("fade_start_time")

                    if fade_ms > 0 and fade_start is not None:
                        elapsed = (time.monotonic() - fade_start) * 1000  # ms

                        if player.is_running() and not cart.get("fade_done"):
                            # FADE IN: ramp from 1.0 (no duck) to duck_target
                            progress = min(elapsed / fade_ms, 1.0)
                            current_duck = 1.0 - (1.0 - duck_target) * progress
                            duck_volumes.append(current_duck)
                            if progress >= 1.0:
                                cart["fade_done"] = True
                        elif not player.is_running() and cart.get("fade_done"):
                            # FADE OUT: cart finished, ramp from duck_target back to 1.0
                            if "fade_out_start_time" not in cart:
                                cart["fade_out_start_time"] = time.monotonic()
                            fade_out_elapsed = (time.monotonic() - cart["fade_out_start_time"]) * 1000
                            progress = min(fade_out_elapsed / fade_ms, 1.0)
                            current_duck = duck_target + (1.0 - duck_target) * progress
                            duck_volumes.append(current_duck)
                            if progress >= 1.0:
                                cart["fade_out_done"] = True
                        else:
                            duck_volumes.append(duck_target)
                    else:
                        # No fade configured - instant ducking
                        if player.is_running():
                            duck_volumes.append(duck_target)

                if duck_volumes:
                    min_duck = min(duck_volumes)
                    mixed *= min_duck

            for cart_id, cart_data in list(self._cart_players.items()):
                player = cart_data["player"]
                cart_queue = self._cart_buffers.get(cart_id)
                fade_pending = (
                    cart_data.get("duck_volume") is not None
                    and cart_data.get("fade_duration_ms", 0) > 0
                    and cart_data.get("fade_done")
                    and not cart_data.get("fade_out_done")
                )
                
                # Remove cart only if player is done, buffer is empty, and duck fade-out completed
                if not player.is_running() and (cart_queue is None or cart_queue.empty()) and not fade_pending:
                    dead_carts.append(cart_id)
                    continue

                if cart_queue is None:
                    cart_queue = queue_module.Queue(maxsize=25)
                    self._cart_buffers[cart_id] = cart_queue

                if player.is_running():
                    # Read chunks from cart player up to bounded buffer capacity
                    for _ in range(5):
                        if cart_queue.full():
                            break
                        cart_chunk = player.read_chunk()
                        if cart_chunk is None:
                            break
                        cart_queue.put(cart_chunk)

                # Mix available cart data
                if not cart_queue.empty():
                    cart_chunk = cart_queue.get()
                    cart_data = np.frombuffer(cart_chunk, dtype=np.int16).astype(np.float32)
                    # Mix cart at full volume (or configurable)
                    mixed += cart_data

            # Clean up dead carts - log playback end for reporting
            for cart_id in dead_carts:
                cart_data = self._cart_players.pop(cart_id, None)
                self._cart_buffers.pop(cart_id, None)
                if cart_data:
                    # Log playback end for Playback Reports
                    playback_log_id = cart_data.get("playback_log_id")
                    if playback_log_id:
                        try:
                            playback_logger = get_playback_logger()
                            playback_logger.log_end(playback_log_id)
                        except Exception as e:
                            logger.error(f"Failed to log cart playback end: {e}")

        return mixed

    def _mix_tts(self, mixed: np.ndarray) -> np.ndarray:
        """Mix in TTS announcement audio (voice + bed)."""
        with self._lock:
            dead_tts = []

            for tts_id, tts_data in list(self._tts_players.items()):
                player = tts_data["player"]

                if not player.is_running():
                    dead_tts.append(tts_id)
                    continue

                tts_chunk = player.read_chunk()
                if tts_chunk is None:
                    dead_tts.append(tts_id)
                    continue

                tts_audio = np.frombuffer(tts_chunk, dtype=np.int16).astype(np.float32)

                # Ensure same length as mixed
                if len(tts_audio) < len(mixed):
                    tts_audio = np.pad(tts_audio, (0, len(mixed) - len(tts_audio)), 'constant')
                elif len(tts_audio) > len(mixed):
                    tts_audio = tts_audio[:len(mixed)]

                mixed += tts_audio

            # Mix in bed player if active
            if self._tts_bed_player and self._tts_bed_player.is_running():
                bed_chunk = self._tts_bed_player.read_chunk()
                if bed_chunk is not None:
                    bed_audio = np.frombuffer(bed_chunk, dtype=np.int16).astype(np.float32)
                    if len(bed_audio) < len(mixed):
                        bed_audio = np.pad(bed_audio, (0, len(mixed) - len(bed_audio)), 'constant')
                    elif len(bed_audio) > len(mixed):
                        bed_audio = bed_audio[:len(mixed)]
                    mixed += bed_audio

            # Cleanup dead TTS players
            for tts_id in dead_tts:
                self._tts_players.pop(tts_id, None)

        return mixed

    def _mix_mic(self, mixed: np.ndarray) -> np.ndarray:
        """Mix in microphone audio from browser."""
        try:
            # Get available mic data and append to our raw persistent buffer
            while not self._mic_buffer.empty():
                mic_data = self._mic_buffer.get_nowait()
                self._mic_raw_buffer.extend(mic_data)

            # We need CHUNK_FRAMES of MONO audio (1 channel, 16-bit)
            expected_bytes = CHUNK_FRAMES * SAMPLE_WIDTH
            max_bytes = expected_bytes * 4  # Cap mic jitter buffer to ~93ms
            if len(self._mic_raw_buffer) > max_bytes:
                del self._mic_raw_buffer[:-max_bytes]

            if len(self._mic_raw_buffer) >= expected_bytes:
                # Extract exactly the required bytes
                mic_chunk = self._mic_raw_buffer[:expected_bytes]
                self._mic_raw_buffer = self._mic_raw_buffer[expected_bytes:]

                # Convert to Float32
                mic_mono = np.frombuffer(mic_chunk, dtype=np.int16).astype(np.float32)

                # Duplicate mono samples to stereo [M0, M1] -> [M0, M0, M1, M1]
                mic_stereo = np.repeat(mic_mono, 2)

                # Mix mic with configured amplifier gain
                if self._mic_amplifier != 1.0:
                    mic_stereo *= self._mic_amplifier
                    
                mixed += mic_stereo

        except Exception as e:
            logger.debug(f"MIC mix error: {e}")

        return mixed

    def _calculate_vu(self, samples: np.ndarray) -> float:
        """Calculate VU level in dB from PCM samples."""
        if len(samples) == 0:
            return -120.0
        rms = np.sqrt(np.mean(samples.astype(np.float32) ** 2))
        if rms < 1:
            return -120.0
        vu_db = 20.0 * math.log10(rms / 32768.0)
        return max(-120.0, vu_db)

    def _calculate_stereo_vu(self, samples: np.ndarray) -> tuple[float, float, float, bool]:
        """Calculate stereo L/R dBFS, clip detection, and average VU."""
        if len(samples) < 2:
            return -120.0, -120.0, -120.0, False
        arr = samples.astype(np.float32)
        left = arr[0::2]
        right = arr[1::2]
        def _db(ch: np.ndarray) -> float:
            if len(ch) == 0:
                return -120.0
            r = float(np.sqrt(np.mean(ch ** 2)))
            return max(-120.0, 20.0 * math.log10(r / 32768.0)) if r >= 1.0 else -120.0
        l_db = _db(left)
        r_db = _db(right)
        avg_db = max(l_db, r_db) if (l_db == -120.0 or r_db == -120.0) else (l_db + r_db) / 2.0
        clip = bool(np.max(np.abs(arr)) >= 32700.0)
        return avg_db, l_db, r_db, clip

    def _broadcast_audio(self, pcm_data: bytes):
        """Send PCM data to all registered audio callbacks."""
        if not pcm_data or not self._audio_callbacks:
            return
        for callback in list(self._audio_callbacks):
            try:
                callback(pcm_data, False)
            except Exception as e:
                logger.error(f"Audio callback error: {e}")
                # Don't remove callback on transient errors - only if really disconnected
                # The websocket handler removes it in its finally block

    def _broadcast_command(self, cmd: str):
        """Send a JSON command to all audio callbacks (e.g. 'flush')."""
        if not self._audio_callbacks:
            return
        cmd_bytes = json.dumps({"cmd": cmd}).encode('utf-8')
        for callback in list(self._audio_callbacks):
            try:
                callback(cmd_bytes, True)
            except Exception as e:
                logger.error(f"Command callback error: {e}")

    def _stop_audio_streaming(self):
        """Stop the audio streaming thread."""
        self._audio_streaming = False
        if self._audio_stream_thread and self._audio_stream_thread.is_alive():
            self._audio_stream_thread.join(timeout=2.0)
            self._audio_stream_thread = None

    # ─── Playback Control ───────────────────────────────────────

    def play(self):
        """Start or resume playback."""
        with self._lock:
            if self._state == PlaybackState.paused:
                if getattr(self, "_pause_started_at", None):
                    self._paused_accumulated = getattr(self, "_paused_accumulated", 0.0) + (
                        time.monotonic() - self._pause_started_at
                    )
                    self._pause_started_at = None
                self._state = PlaybackState.playing
                logger.info("Resumed playback")
                self._broadcast_status()
                return

            if not self._queue:
                # Try to pull from Redis if local queue is empty
                if self.redis_sync:
                    try:
                        item_json = self.redis_sync.lpop(self.queue_key)
                        if item_json:
                            import json
                            data = json.loads(item_json)
                            self._queue.append(_track_from_dict(data))
                            self.save_local_queue()
                    except Exception as e:
                        logger.error(f"Error popping from Redis queue in play(): {e}")

            if not self._queue:
                logger.warning("Queue is empty, nothing to play")
                return

            if self._current_index < 0:
                self._current_index = 0

            self._play_current()

    def _compute_track_linear_gain(self, track: TrackData) -> float:
        gain_db = 0.0
        if getattr(track, "integrated_lufs", None) is not None:
            gain_db += max(min(settings.target_lufs - track.integrated_lufs, 15.0), -15.0)
        gain_db += max(min(float(getattr(track, "amp_db", 0.0) or 0.0), 15.0), -15.0)
        linear = (10.0 ** (gain_db / 20.0)) * max(0.0, min(2.0, float(getattr(track, "playback_level", 1.0) or 1.0)))
        return linear

    def _dispatch_on_air_metadata(self, track: TrackData):
        """Send Icecast + external metadata (Webhooks, TuneIn, RDS) respecting do_not_send_title."""
        loop = getattr(self, "_main_loop", None)
        if not (loop and loop.is_running()):
            return
        if getattr(track, "do_not_send_title", False):
            artist = ""
            title = self.icecast_client.settings.get("icecast_name", "On Air")
        else:
            artist = track.artist
            title = track.title

        asyncio.run_coroutine_threadsafe(
            self.icecast_client.update_metadata(artist, title),
            loop,
        )
        from app.services.encoder_manager import get_encoder_manager
        asyncio.run_coroutine_threadsafe(
            get_encoder_manager(self.station_id).update_metadata_all(
                artist,
                title,
                do_not_send_title=bool(getattr(track, "do_not_send_title", False)),
            ),
            loop,
        )
        self._schedule_auto_intro(track)

    @staticmethod
    def compute_auto_intro_delay_ms(
        intro_ms: int,
        sweeper_duration_ms: int,
        safety_margin_ms: int = 200,
    ) -> Optional[int]:
        """Compute trigger delay (ms) so a sweeper finishes just before intro_ms.

        Returns None if the sweeper would exceed intro_ms or inputs are invalid.
        """
        if intro_ms <= 0 or sweeper_duration_ms <= 0:
            return None
        if sweeper_duration_ms > intro_ms:
            return None
        return max(0, intro_ms - sweeper_duration_ms - max(0, safety_margin_ms))

    def update_auto_intro_settings(self, cfg: Dict[str, Any]):
        """Update Auto Intro settings at runtime."""
        with self._lock:
            self._auto_intro_settings.update(cfg)

    def _pick_auto_intro_sweeper(self, max_duration_ms: int) -> Optional[tuple[str, int]]:
        """Find an eligible sweeper audio file under AUDIO_DIR fitting within max_duration_ms."""
        cat = str(self._auto_intro_settings.get("sweeper_category", "Jingle") or "Jingle").lower()
        audio_root = Path(settings.audio_dir)
        if not audio_root.exists():
            return None

        candidates: list[Path] = []
        for ext in ("*.mp3", "*.wav", "*.ogg", "*.flac", "*.m4a"):
            for p in audio_root.rglob(ext):
                if cat in str(p.parent).lower() or cat in p.name.lower():
                    candidates.append(p)
        if not candidates:
            return None

        random.shuffle(candidates)
        for p in candidates[:15]:
            dur_ms = int(get_audio_duration(str(p)) * 1000)
            if 0 < dur_ms <= max_duration_ms:
                return str(p), dur_ms
        return None

    def _schedule_auto_intro(self, track: TrackData):
        """Schedule an automatic sweeper overlay over the incoming track's intro_ms."""
        if self._auto_intro_timer is not None:
            try:
                self._auto_intro_timer.cancel()
            except Exception:
                pass
            self._auto_intro_timer = None

        if not self._auto_intro_settings.get("enabled"):
            return
        intro_ms = int(getattr(track, "intro_ms", 0) or 0)
        min_intro = int(self._auto_intro_settings.get("min_intro_ms", 3000) or 3000)
        if intro_ms < min_intro:
            return
        if getattr(track, "file_type", "Music") in ("Jingle", "Commercial", "Station ID", "Voice Track", "Bed"):
            return

        picked = self._pick_auto_intro_sweeper(intro_ms)
        if not picked:
            return
        sweeper_path, sweeper_dur_ms = picked
        margin = int(self._auto_intro_settings.get("safety_margin_ms", 200) or 200)
        delay_ms = self.compute_auto_intro_delay_ms(intro_ms, sweeper_dur_ms, margin)
        if delay_ms is None:
            return

        duck_vol = float(self._auto_intro_settings.get("duck_volume", 0.35))

        def _fire():
            if self._state == PlaybackState.playing:
                self.play_cart(sweeper_path, duck_volume=duck_vol, fade_duration_ms=250)

        if delay_ms == 0:
            _fire()
        else:
            timer = threading.Timer(delay_ms / 1000.0, _fire)
            timer.daemon = True
            timer.start()
            self._auto_intro_timer = timer

        async def _send_external():
            try:
                from app.database import get_session_sync
                from app.models.models import AppSetting
                from app.services.metadata_dispatcher import (
                    dispatch_webhook,
                    dispatch_tunein_air,
                    dispatch_rds_text,
                )
                from sqlalchemy import select
                import json as _json

                sf = get_session_sync()
                if sf is None:
                    return
                async with sf() as session:
                    res = await session.execute(
                        select(AppSetting).where(
                            AppSetting.station_id == self.station_id,
                            AppSetting.key.in_([
                                "metadata_webhooks",
                                "tunein_enabled", "tunein_partner_id", "tunein_partner_key", "tunein_station_id",
                                "rds_enabled", "rds_host", "rds_port",
                            ])
                        )
                    )
                    cfg = {r.key: r.value for r in res.scalars().all()}

                webhooks_raw = cfg.get("metadata_webhooks")
                if webhooks_raw:
                    for wh in _json.loads(webhooks_raw):
                        if wh.get("enabled", True) and wh.get("url"):
                            await dispatch_webhook(
                                wh["url"],
                                {"artist": artist, "title": title, "file_type": getattr(track, "file_type", "Music")},
                                fmt=wh.get("format", "json"),
                            )
                if cfg.get("tunein_enabled") == "true":
                    await dispatch_tunein_air(
                        cfg.get("tunein_partner_id", ""),
                        cfg.get("tunein_partner_key", ""),
                        cfg.get("tunein_station_id", ""),
                        artist,
                        title,
                    )
                if cfg.get("rds_enabled") == "true" and cfg.get("rds_host"):
                    await dispatch_rds_text(
                        cfg["rds_host"],
                        int(cfg.get("rds_port") or 5000),
                        f"{artist} - {title}" if artist else title,
                    )
            except Exception as exc:
                logger.debug(f"External metadata dispatch skipped/failed: {exc}")

        asyncio.run_coroutine_threadsafe(_send_external(), loop)

    def _play_current(self):
        """Internal method to start playing the track at self._current_index."""
        # Always reset Voice Track state when starting a new track.
        # This prevents the previous track's VT from continuing to play
        # (with ducking) over the new track.
        self._vt_triggered = False
        self._vt_active = False
        if getattr(self, '_vt_player', None):
            self._vt_player.stop()
            self._vt_player = None

        if not (0 <= self._current_index < len(self._queue)):
            logger.warning("No track to play at current index")
            self._state = PlaybackState.stopped
            self._broadcast_status()
            return

        track = self._queue[self._current_index]

        # Flush browser buffer before starting new track
        self._broadcast_command("flush")

        # Stop current player if any
        if self._music_player:
            self._music_player.stop()
            self._music_player = None

        # Start new PyAV player
        filepath = self._resolve_path(track.filename)
        if not filepath:
            logger.error(f"File not found: {track.filename}, skipping to next track")
            # Skip to next track
            self._current_index += 1
            if self._current_index < len(self._queue):
                self._play_current()
            else:
                self._state = PlaybackState.stopped
                self._broadcast_status()
            return

        self._hydrate_track_cue_points_sync(track)
        cue_in_sec = (track.cue_in_ms / 1000.0) if getattr(track, "cue_in_ms", 0) > 0 else 0.0
        self._music_player = PyAVPlayer(filepath, volume=self._volume, seek_position=cue_in_sec)
        self._music_player.start()

        # Check if player started successfully
        if not self._music_player.is_running():
            logger.error(f"Failed to start player for: {track.filename}, skipping to next track")
            self._current_index += 1
            if self._current_index < len(self._queue):
                self._play_current()
            else:
                self._state = PlaybackState.stopped
                self._broadcast_status()
            return

        self._state = PlaybackState.playing
        self._duration = track.duration if track.duration > 0 else get_audio_duration(filepath)
        self._cue_in_offset = cue_in_sec
        self._paused_accumulated = 0.0
        self._pause_started_at = None
        self._position = cue_in_sec
        self._play_start_time = time.monotonic()

        self._current_track_linear_gain = self._compute_track_linear_gain(track)

        logger.info(f"Playing: {self._get_track_name(track)}")

        # Log playback start for reporting (preserving FileType e.g. Commercial)
        try:
            playback_logger = get_playback_logger()
            log_id = playback_logger.log_start({
                "track_id": track.id,
                "filename": track.filename,
                "title": track.title,
                "artist": track.artist,
                "file_type": getattr(track, "file_type", "Music") or "Music",
                "duration": self._duration,
            })
            self._current_log_id = log_id
        except Exception as e:
            logger.error(f"Failed to log playback start: {e}")
            self._current_log_id = None

        # Start crossfade monitor
        self._start_crossfade_monitor()
        self._broadcast_status()

        # Update Icecast & external metadata (Webhooks, TuneIn, RDS)
        self._dispatch_on_air_metadata(track)


    def _resolve_path(self, filename: str) -> Optional[str]:
        """Resolve a filename to an absolute path.
        Handles non-UTF8 filenames by trying multiple encodings."""
        # Try to check if file exists using the raw bytes approach
        def _check_path(p: Path) -> bool:
            try:
                return p.exists()
            except (UnicodeDecodeError, UnicodeEncodeError):
                return False

        def _check_bytes_path(fs_path: bytes) -> bool:
            try:
                return os.path.exists(fs_path)
            except Exception:
                return False

        # Try as absolute path
        path = Path(filename)
        if path.is_absolute():
            if _check_path(path):
                return str(path)
            # Try with filesystem bytes
            try:
                fs_path = os.fsencode(str(path))
                if _check_bytes_path(fs_path):
                    return str(path)
            except Exception:
                pass
            # Try latin-1 encoding
            try:
                fs_path = filename.encode('latin-1')
                if _check_bytes_path(fs_path):
                    return filename
            except Exception:
                pass

        # Try relative to audio_dir
        audio_path = Path(settings.audio_dir) / filename
        if _check_path(audio_path):
            return str(audio_path)
        # Try with filesystem bytes
        try:
            audio_dir_bytes = os.fsencode(str(settings.audio_dir))
            filename_bytes = filename.encode('latin-1')
            fs_path = audio_dir_bytes + b'/' + filename_bytes
            if _check_bytes_path(fs_path):
                return filename
        except Exception:
            pass

        return None


    def pause(self):
        """Pause playback."""
        with self._lock:
            if self._state != PlaybackState.playing:
                return

            self._position = self._get_position()
            self._pause_started_at = time.monotonic()
            self._stop_crossfade_monitor()
            self._state = PlaybackState.paused
            logger.info("Paused playback")
            self._broadcast_command("flush")
            self._broadcast_status()

    def stop(self, fade_out_ms: int = 0):
        """Stop playback with optional fade out."""
        with self._lock:
            self._stop_crossfade_monitor()

            # If already fading out, don't start another fade out
            if getattr(self, '_fading_out', False):
                if fade_out_ms > 0:
                    return # ignore duplicate fade out request
                else:
                    self._fading_out = False # cancel fade out for immediate stop

            if fade_out_ms > 0 and self._state == PlaybackState.playing:
                self._fade_out(fade_out_ms)
                return

            # Log playback end if we have a pending log_id
            try:
                playback_logger = get_playback_logger()
                if self._current_log_id:
                    playback_logger.log_end(self._current_log_id)
                    self._current_log_id = None
            except Exception as e:
                logger.error(f"Failed to log playback end on stop: {e}")

            # Log royalty event for the track that was playing
            self._log_royalty_for_current()

            if self._music_player:
                self._music_player.stop()
                self._music_player = None

            self._state = PlaybackState.stopped
            self._position = 0.0
            self._vu_level = -60.0
            logger.info("Stopped playback")
            self._broadcast_command("flush")
            self._broadcast_status()

    def next(self, fade_out_ms: int = 0):
        """Skip to next track with optional fade out."""
        with self._lock:
            self._stop_crossfade_monitor()

            if getattr(self, '_fading_out', False):
                if fade_out_ms > 0:
                    return # ignore duplicate
                else:
                    self._fading_out = False

            if fade_out_ms > 0 and self._state == PlaybackState.playing:
                # Trigger a crossfade if possible, otherwise fade out
                next_idx = self._current_index + 1
                if next_idx < len(self._queue):
                    self._start_crossfade()
                    return
                else:
                    self._fade_out(fade_out_ms, advance=True)
                    return

            # Log playback end for the current track before advancing
            try:
                playback_logger = get_playback_logger()
                if self._current_log_id:
                    playback_logger.log_end(self._current_log_id)
                    self._current_log_id = None
            except Exception as e:
                logger.error(f"Failed to log playback end on next: {e}")

            # Log royalty event for the track that was playing
            self._log_royalty_for_current()

            next_idx = self._current_index + 1
            
            # Check if we have more in local queue, if not try to pop from Redis
            if next_idx >= len(self._queue):
                if self.redis_sync:
                    try:
                        item_json = self.redis_sync.lpop(self.queue_key)
                        if item_json:
                            import json
                            data = json.loads(item_json)
                            self._queue.append(_track_from_dict(data))
                            self.save_local_queue()
                    except Exception as e:
                        logger.error(f"Error popping from Redis queue: {e}")

            if next_idx >= len(self._queue):
                logger.warning("No more tracks in queue")
                self._state = PlaybackState.stopped
                self._position = 0.0
                self._vu_level = -60.0
                self._broadcast_command("flush")
                self._broadcast_status()
                return

            self._current_index = next_idx
            self._play_current()

    def prev(self):
        """Go back to previous track."""
        with self._lock:
            self._stop_crossfade_monitor()

            # Log end for current track before going back
            try:
                playback_logger = get_playback_logger()
                if self._current_log_id:
                    playback_logger.log_end(self._current_log_id)
                    self._current_log_id = None
            except Exception as e:
                logger.error(f"Failed to log playback end on prev: {e}")

            # Log royalty event for the track that was playing
            self._log_royalty_for_current()

            prev_idx = max(0, self._current_index - 1)
            self._current_index = prev_idx
            self._play_current()

    def play_index(self, index: int) -> bool:
        """Jump to a specific track in the queue by index."""
        with self._lock:
            self._stop_crossfade_monitor()

            # Log end for current track before jumping to new one
            try:
                playback_logger = get_playback_logger()
                if self._current_log_id:
                    playback_logger.log_end(self._current_log_id)
                    self._current_log_id = None
            except Exception as e:
                logger.error(f"Failed to log playback end on play_index: {e}")

            # Log royalty event for the track that was playing
            self._log_royalty_for_current()

            if index < 0:
                logger.warning(f"Invalid queue index: {index}")
                return False
                
            if index >= len(self._queue):
                # We need to pop from Redis
                if self.redis_sync:
                    needed = index - len(self._queue) + 1
                    try:
                        import json
                        
                        for _ in range(needed):
                            item_json = self.redis_sync.lpop(self.queue_key)
                            if item_json:
                                data = json.loads(item_json)
                                self._queue.append(_track_from_dict(data))
                            else:
                                break
                    except Exception as e:
                        logger.error(f"Error popping from Redis for play_index: {e}")

            if index >= len(self._queue):
                logger.warning(f"Invalid queue index: {index}")
                return False

            # Clear Voice Track state
            self._vt_triggered = False
            self._vt_active = False
            if getattr(self, '_vt_player', None):
                self._vt_player.stop()
                self._vt_player = None
                
            self._current_index = index
            self._play_current()
            return True
    def _fade_out(self, duration_ms: int, advance: bool = False):
        """Fade out volume over duration_ms, then optionally advance."""
        if not self._music_player:
            if advance:
                self.next(0)
            else:
                self.stop(0)
            return

        self._fading_out = True
        steps = 20
        interval = duration_ms / steps / 1000.0
        start_vol = self._volume

        def _fade_step(step):
            with self._lock:
                if not getattr(self, '_fading_out', False) or self._state != PlaybackState.playing:
                    # Cancelled
                    return

                if step > steps:
                    self._fading_out = False
                    if advance:
                        self.next(0)
                    else:
                        self.stop(0)
                    return

                vol = start_vol * (1.0 - step / steps)
                if self._music_player:
                    self._music_player.set_volume(vol)
            
            threading.Timer(interval, _fade_step, [step + 1]).start()

        threading.Timer(0, _fade_step, [1]).start()

    # ─── Crossfade ──────────────────────────────────────────────

    def set_crossfade_settings(self, fade_in_ms: int, fade_out_ms: int,
                                mix_point_ms: int, trigger_mix_at_db: float,
                                start_fade_out_on_mix: bool,
                                enabled: bool = True):
        """Update crossfade settings at runtime."""
        with self._lock:
            self._cf_enabled = bool(enabled)
            self._cf_fade_in_ms = fade_in_ms
            self._cf_fade_out_ms = fade_out_ms
            self._cf_mix_point_ms = mix_point_ms
            self._cf_trigger_mix_at_db = trigger_mix_at_db
            self._cf_start_fade_out_on_mix = start_fade_out_on_mix
            if not self._cf_enabled:
                self._stop_crossfade_monitor()
            logger.info(
                f"Crossfade settings updated: enabled={self._cf_enabled}, fade_in={fade_in_ms}ms, "
                f"fade_out={fade_out_ms}ms, mix_point={mix_point_ms}ms, "
                f"trigger={trigger_mix_at_db}dB, "
                f"start_fade_out_on_mix={start_fade_out_on_mix}"
            )

    def _start_crossfade_monitor(self):
        """Start background thread monitoring playback position for crossfade trigger."""
        self._stop_crossfade_monitor()

        with self._lock:
            if not self._cf_enabled or self._crossfading or self._state != PlaybackState.playing:
                return
            next_idx = self._current_index + 1
            if next_idx >= len(self._queue):
                # Try to peek in Redis
                if self.redis_sync and self.redis_sync.llen(self.queue_key) > 0:
                    pass # We have tracks in Redis, continue monitor
                else:
                    return

            self._crossfade_monitor_running = True

        def _monitor_loop():
            logger.info("Crossfade monitor started")
            while self._crossfade_monitor_running:
                try:
                    with self._lock:
                        if self._crossfading or self._state != PlaybackState.playing:
                            break

                        position = self._get_position()
                        duration = self._duration

                        if duration <= 0:
                            time.sleep(0.2)
                            continue

                        next_idx = self._current_index + 1
                        if next_idx >= len(self._queue) and not (self.redis_sync and self.redis_sync.llen(self.queue_key) > 0):
                            break

                        current_track = self._queue[self._current_index]

                        # Check Voice Track trigger
                        if self._should_trigger_voice_track(current_track, position, duration):
                            logger.info(f"Voice track triggered at {position:.1f}s")
                            self._start_voice_track(current_track)

                        # Check Crossfade trigger
                        if not self._crossfading:
                            # If VT is active, trigger crossfade when VT reaches its outro overlap point
                            if self._vt_active and self._vt_player:
                                vt_position = self._vt_player._position
                                vt_duration = self._vt_player._duration
                                cf_trigger_pos = max(0, vt_duration - current_track.vt_outro_overlap)
                                if vt_position >= cf_trigger_pos:
                                    logger.info(f"Crossfade triggered by Voice Track at VT pos {vt_position:.1f}s")
                                    self._start_crossfade()
                            else:
                                # VT is not active (either no VT, or VT already finished).
                                # However, if a VT is scheduled but hasn't started yet, we must WAIT for it.
                                if current_track.voice_track_id and not self._vt_triggered and current_track.vt_filename:
                                    # Still waiting for VT to trigger, do not trigger normal crossfade yet.
                                    pass
                                else:
                                    # Trigger crossfade by track mix_out_ms / cue_out_ms / FileType mix_point or global mix_point
                                    track_mix_ms = getattr(current_track, "mix_point_ms", -1)
                                    mix_point_sec = (track_mix_ms / 1000.0) if track_mix_ms and track_mix_ms > 0 else (self._cf_mix_point_ms / 1000.0)
                                    cue_out_ms = getattr(current_track, "cue_out_ms", -1)

                                    if cue_out_ms and cue_out_ms > 0 and position >= (cue_out_ms / 1000.0):
                                        logger.info(f"Hard cue_out reached at {position:.2f}s, advancing track")
                                        self._on_track_end()
                                        continue

                                    if getattr(current_track, "mix_out_ms", -1) > 0:
                                        trigger_position = current_track.mix_out_ms / 1000.0
                                    elif cue_out_ms and cue_out_ms > 0:
                                        trigger_position = max(0.0, (cue_out_ms / 1000.0) - mix_point_sec)
                                    else:
                                        trigger_position = duration - mix_point_sec

                                    db_triggered = (
                                        self._cf_trigger_mix_at_db < 0
                                        and position >= max(0.0, duration - 12.0)
                                        and self._vu_level <= self._cf_trigger_mix_at_db
                                    )

                                    if position >= trigger_position or db_triggered:
                                        logger.info(
                                            f"Crossfade triggered (pos={position:.1f}s, db_trigger={db_triggered}, vu={self._vu_level:.1f}dB)"
                                        )
                                        self._start_crossfade()

                except Exception as e:
                    logger.error(f"Crossfade monitor error: {e}")

                time.sleep(0.2)

            logger.info("Crossfade monitor stopped")

        self._crossfade_monitor_thread = threading.Thread(
            target=_monitor_loop,
            daemon=True,
            name="crossfade-monitor"
        )
        self._crossfade_monitor_thread.start()

    def _stop_crossfade_monitor(self):
        """Stop the crossfade monitor thread."""
        self._crossfade_monitor_running = False
        if self._crossfade_monitor_thread and self._crossfade_monitor_thread.is_alive():
            self._crossfade_monitor_thread.join(timeout=1.0)
            self._crossfade_monitor_thread = None

    def _resolve_vt_trigger_pos(self, track: TrackData, duration: float) -> float:
        """Compute the playback position (in seconds) when a track's voice track should start."""
        vt_overlap = getattr(track, "vt_intro_overlap", 0.0) or 0.0
        if vt_overlap <= 0 and getattr(track, "vt_filename", None):
            vt_path = str(Path(settings.audio_dir) / "voice_tracks" / track.vt_filename)
            if os.path.exists(vt_path):
                vt_dur = get_audio_duration(vt_path)
                if vt_dur > 0:
                    vt_overlap = vt_dur
        return max(0.0, duration - vt_overlap)

    def is_voice_track_active(self) -> bool:
        """Return True while a voice track is currently playing."""
        with self._lock:
            return bool(self._vt_active)

    def is_overlay_active(self) -> bool:
        """Return True while any overlay cart/TTS player is running."""
        with self._lock:
            return any(
                cart.get("player") is not None and cart["player"].is_running()
                for cart in self._cart_players.values()
            )

    def is_teaser_active(self) -> bool:
        """Return True while the currently playing queue track is a generated Teaser."""
        with self._lock:
            if self._state != PlaybackState.playing:
                return False
            if not (0 <= self._current_index < len(self._queue)):
                return False
            track = self._queue[self._current_index]
            norm_path = (getattr(track, "filename", "") or "").replace("\\", "/").lower()
            title = getattr(track, "title", "") or ""
            return "/teasers/" in norm_path or title.startswith("🎵 Coming up...")

    def is_voice_track_imminent(self, window_sec: float = 5.0) -> bool:
        """Return True if the current track has a pending voice track starting within window_sec."""
        with self._lock:
            if self._state != PlaybackState.playing or self._vt_triggered:
                return False
            if not (0 <= self._current_index < len(self._queue)):
                return False
            track = self._queue[self._current_index]
            if not track.voice_track_id or not track.vt_filename:
                return False
            duration = self._duration
            if duration <= 0:
                return False
            position = self._get_position()
            trigger_pos = self._resolve_vt_trigger_pos(track, duration)
            return position >= (trigger_pos - max(0.0, window_sec))

    def _should_trigger_voice_track(self, track: TrackData, position: float, duration: float) -> bool:
        """Decide whether to start the track's voice track now, deferring if an overlay is active."""
        if not track.voice_track_id or self._vt_triggered or duration <= 0:
            return False
        trigger_pos = self._resolve_vt_trigger_pos(track, duration)
        if position < trigger_pos:
            return False
        if self.is_overlay_active() and (duration - position) > 0.5:
            return False
        return True

    def _start_voice_track(self, track: TrackData):
        """Start playing a voice track attached to the current track."""
        with self._lock:
            if not track.vt_filename:
                return
            try:
                import os
                from pathlib import Path
                vt_path = str(Path(settings.audio_dir) / "voice_tracks" / track.vt_filename)
                if not os.path.exists(vt_path):
                    logger.error(f"Voice track file not found: {vt_path}")
                    self._vt_triggered = True  # Mark as triggered so we don't get stuck
                    return
                self._vt_player = PyAVPlayer(vt_path, volume=1.0)
                self._vt_player.start()
                self._vt_active = True
                self._vt_triggered = True
                # WAV files often report duration=0 in PyAV. Get real duration.
                if self._vt_player._duration <= 0:
                    real_dur = get_audio_duration(vt_path)
                    if real_dur > 0:
                        self._vt_player._duration = real_dur
                        logger.info(f"Voice track duration corrected: {real_dur:.1f}s")
                logger.info(f"Started voice track: {track.vt_filename} (dur={self._vt_player._duration:.1f}s)")
            except Exception as e:
                logger.error(f"Failed to start voice track: {e}")

    def _mix_voice_track(self, mixed: np.ndarray) -> np.ndarray:
        """Mix in voice track audio and apply ducking to the primary mixed audio."""
        if not self._vt_active or not self._vt_player:
            return mixed

        vt_chunk = self._vt_player.read_chunk()
        if vt_chunk is None:
            # Voice track ended
            self._vt_active = False
            self._vt_player.stop()
            self._vt_player = None
            return mixed

        # Ensure shapes match
        vt_data = np.frombuffer(vt_chunk, dtype=np.int16).astype(np.float32)
        music_data = mixed.astype(np.float32)
        
        if len(vt_data) < len(music_data):
            # Pad vt_data with zeros if it's shorter
            vt_data = np.pad(vt_data, (0, len(music_data) - len(vt_data)), 'constant')
        elif len(vt_data) > len(music_data):
            vt_data = vt_data[:len(music_data)]

        # Apply ducking to music
        music_data *= self._vt_ducking_level

        # Mix
        mixed_float = music_data + vt_data
        return np.clip(mixed_float, -32768, 32767).astype(np.int16)

    def _start_crossfade(self):
        """
        Start crossfading: begin playing the next track at volume 0
        while fading out the current track.
        """
        with self._lock:
            if self._crossfading or self._state != PlaybackState.playing:
                return

            next_idx = self._current_index + 1
            
            if next_idx >= len(self._queue):
                if self.redis_sync:
                    try:
                        item_json = self.redis_sync.lpop(self.queue_key)
                        if item_json:
                            import json
                            data = json.loads(item_json)
                            self._queue.append(_track_from_dict(data))
                            self.save_local_queue()
                    except Exception as e:
                        logger.error(f"Error popping for crossfade: {e}")
                        
            if next_idx >= len(self._queue):
                logger.info("No next track for crossfade")
                return

            next_track = self._queue[next_idx]
            logger.info(
                f"Starting crossfade: fading out current, "
                f"fading in '{self._get_track_name(next_track)}'"
            )

            self._crossfading = True
            self._crossfade_progress = 0.0

            # Start next track player
            filepath = self._resolve_path(next_track.filename)
            if not filepath:
                logger.error(f"Next track file not found: {next_track.filename}")
                self._crossfading = False
                self.next()
                return

            self._hydrate_track_cue_points_sync(next_track)
            next_cue_in = (next_track.cue_in_ms / 1000.0) if getattr(next_track, "cue_in_ms", 0) > 0 else 0.0
            self._next_player = PyAVPlayer(filepath, volume=self._volume, seek_position=next_cue_in)
            self._next_player.start()

    def _finalize_crossfade(self):
        """Swap players after crossfade completes."""
        with self._lock:
            logger.info("Finalizing crossfade - swapping players")

            # Log playback end for the track that just finished
            try:
                playback_logger = get_playback_logger()
                if self._current_log_id:
                    playback_logger.log_end(self._current_log_id)
                    self._current_log_id = None
            except Exception as e:
                logger.error(f"Failed to log playback end on crossfade: {e}")

            # Log royalty event for the track that just finished
            self._log_royalty_for_current()

            # Stop old player
            if self._music_player:
                self._music_player.stop()

            # Swap
            self._music_player = self._next_player
            self._next_player = None

            if self._music_player:
                self._music_player.set_volume(self._volume)

            next_idx = self._current_index + 1
            if next_idx < len(self._queue):
                # Clear Voice Track state
                self._vt_triggered = False
                self._vt_active = False
                if getattr(self, '_vt_player', None):
                    self._vt_player.stop()
                    self._vt_player = None

                self._current_index = next_idx
                next_track = self._queue[self._current_index]
                self._duration = next_track.duration if next_track.duration > 0 else get_audio_duration(
                    self._resolve_path(next_track.filename) or ""
                )
                next_cue_in = (next_track.cue_in_ms / 1000.0) if getattr(next_track, "cue_in_ms", 0) > 0 else 0.0
                self._cue_in_offset = next_cue_in
                self._paused_accumulated = 0.0
                self._pause_started_at = None
                self._position = next_cue_in
                self._play_start_time = time.monotonic()

                # Update LUFS + FileType amp_db + playback_level linear gain for incoming track
                self._current_track_linear_gain = self._compute_track_linear_gain(next_track)

                # Update Icecast & external metadata safely for incoming track
                self._dispatch_on_air_metadata(next_track)

                # Log playback start for the new track
                try:
                    track = next_track
                    playback_logger = get_playback_logger()
                    log_id = playback_logger.log_start({
                        "track_id": track.id,
                        "filename": track.filename,
                        "title": track.title,
                        "artist": track.artist,
                        "file_type": getattr(track, "file_type", "Music") or "Music",
                        "duration": self._duration,
                    })
                    self._current_log_id = log_id
                except Exception as e:
                    logger.error(f"Failed to log playback start on crossfade: {e}")
                    self._current_log_id = None

            self._crossfading = False

            self._crossfade_progress = 0.0
            self._start_crossfade_monitor()

            logger.info(f"Crossfade complete. Now playing track {self._current_index}")
            self._broadcast_status()

    def _log_royalty_for_current(self):
        """Log royalty event for the currently playing track.
        
        Thread-safe helper that logs the current track's playback to the
        royalty_logs table. Called from stop(), next(), prev(), play_index(),
        _finalize_crossfade(), and _on_track_end().
        """
        try:
            if 0 <= self._current_index < len(self._queue):
                track = self._queue[self._current_index]
                from app.services.royalty_logger import get_royalty_logger
                royalty_logger = get_royalty_logger()
                royalty_logger.log_playback({
                    "track_id": track.id,
                    "filename": track.filename,
                    "title": track.title,
                    "artist": track.artist,
                    "album": track.album,
                    "isrc": track.isrc,
                    "composer": track.composer,
                    "publisher": track.publisher,
                    "file_extension": track.file_extension,
                    "file_type": track.file_type,
                    "duration": track.duration,
                    "played_at": datetime.utcnow(),
                    "duration_played": self._get_position(),
                })
        except Exception as e:
            logger.error(f"Failed to log royalty event: {e}")

    def _on_track_end(self):
        """Handle end of current track - advance to next."""
        with self._lock:
            if self._crossfading:
                self._finalize_crossfade()
                return
            if self._state != PlaybackState.playing:
                return

        # Log playback end with the stored log_id
        try:
            playback_logger = get_playback_logger()
            if self._current_log_id:
                playback_logger.log_end(self._current_log_id)
                self._current_log_id = None
        except Exception as e:
            logger.error(f"Failed to log playback end: {e}")

        # Log royalty event for the track that just finished
        self._log_royalty_for_current()

        self.next()

    # ─── Queue Management ───────────────────────────────────────

    def _extract_metadata(self, filename: str) -> Dict[str, str]:
        """Extract full metadata from filename or tags.
        
        Returns dict with keys: artist, title, album, isrc, composer, publisher.
        """
        result = {
            "artist": "Unknown Artist",
            "title": "Unknown Title",
            "album": "",
            "isrc": "",
            "composer": "",
            "publisher": "",
        }
        
        basename = Path(filename).stem

        # Try to parse "Artist - Title" pattern
        if " - " in basename:
            parts = basename.split(" - ", 1)
            result["artist"] = parts[0].strip()
            result["title"] = parts[1].strip()

        # Try PyAV/Mutagen metadata (overrides filename parsing)
        filepath = self._resolve_path(filename)
        if filepath:
            meta = extract_metadata_pyav(filepath)
            if meta["artist"] != "Unknown Artist":
                result["artist"] = meta["artist"]
            if meta["title"] != "Unknown Title":
                result["title"] = meta["title"]
            if meta["album"]:
                result["album"] = meta["album"]
            if meta["isrc"]:
                result["isrc"] = meta["isrc"]
            if meta["composer"]:
                result["composer"] = meta["composer"]
            if meta["publisher"]:
                result["publisher"] = meta["publisher"]

        # If no title from tags, use filename stem
        if result["title"] == "Unknown Title":
            result["title"] = basename

        return result

    def _get_track_name(self, track: TrackData) -> str:
        """Get formatted track name."""
        return f"{track.artist} - {track.title}"

    def add_to_queue(self, filename: str, artist: Optional[str] = None,
                     title: Optional[str] = None,
                     voice_track_id: Optional[str] = None,
                     vt_filename: Optional[str] = None,
                     vt_intro_overlap: float = 0.0,
                     vt_outro_overlap: float = 0.0,
                     cue_in_ms: int = 0,
                     intro_ms: int = 0,
                     mix_out_ms: int = -1,
                     cue_out_ms: int = -1,
                     segue: Optional[Dict[str, Any]] = None) -> TrackData:
        """Add a track to the end of the queue."""
        path = Path(filename)
        if not path.is_absolute():
            path = Path(settings.audio_dir) / filename

        if not path.exists():
            logger.error(f"File not found: {path}")
            raise FileNotFoundError(f"Audio file not found: {path}")

        resolved = str(path)

        # Extract full metadata (artist, title, album, isrc, composer, publisher)
        meta = self._extract_metadata(str(path))
        artist = artist or meta["artist"]
        title = title or meta["title"]
        album = meta["album"]
        isrc = meta["isrc"]
        composer = meta["composer"]
        publisher = meta["publisher"]

        # Get duration
        duration = get_audio_duration(resolved)

        # Extract file extension from the resolved path
        file_extension = Path(resolved).suffix.lstrip(".").lower()

        track = TrackData(
            id=str(uuid.uuid4()),
            filename=resolved,
            artist=artist,
            title=title,
            album=album,
            duration=duration,
            isrc=isrc,
            composer=composer,
            publisher=publisher,
            file_extension=file_extension,
            voice_track_id=voice_track_id,
            vt_filename=vt_filename,
            vt_intro_overlap=vt_intro_overlap,
            vt_outro_overlap=vt_outro_overlap,
            cue_in_ms=int(cue_in_ms or 0),
            intro_ms=int(intro_ms or 0),
            mix_out_ms=int(mix_out_ms if mix_out_ms is not None else -1),
            cue_out_ms=int(cue_out_ms if cue_out_ms is not None else -1),
            segue=segue,
        )

        with self._lock:
            self._queue.append(track)

        logger.info(f"Added to queue: {self._get_track_name(track)} ({duration:.1f}s)")
        self._broadcast_status()
        self.save_local_queue()
        return track

    def sync_track_cue_points(
        self,
        track_id: str,
        filepath: str,
        cue_in_ms: int = 0,
        intro_ms: int = 0,
        mix_out_ms: int = -1,
        cue_out_ms: int = -1,
    ) -> int:
        """Update cue points in-place for matching tracks already in the live queue."""
        target_name = Path(filepath).name if filepath else ""
        updated = 0
        with self._lock:
            for item in self._queue:
                item_path = getattr(item, "filename", "") or ""
                if (
                    (track_id and getattr(item, "id", "") == track_id)
                    or (filepath and item_path == filepath)
                    or (target_name and Path(item_path).name == target_name)
                ):
                    item.cue_in_ms = int(cue_in_ms or 0)
                    item.intro_ms = int(intro_ms or 0)
                    item.mix_out_ms = int(mix_out_ms if mix_out_ms is not None else -1)
                    item.cue_out_ms = int(cue_out_ms if cue_out_ms is not None else -1)
                    updated += 1
        if updated:
            self.save_local_queue()
        return updated

    async def async_hydrate_track_cue_points(self, track: TrackData) -> None:
        """Fetch latest cue points from MusicTrack in DB for a single TrackData."""
        if not track or not getattr(track, "filename", ""):
            return
        try:
            from sqlalchemy import select, or_
            from app.database import get_session_sync
            from app.models.models import MusicTrack

            sf = get_session_sync()
            if sf is None:
                return

            fp = track.filename
            fn = Path(fp).name if fp else ""
            tid = getattr(track, "id", "") or ""
            conds = [MusicTrack.filepath == fp]
            if tid:
                conds.append(MusicTrack.id == tid)
            if fn:
                conds.append(MusicTrack.filename == fn)

            async with sf() as session:
                res = await session.execute(
                    select(
                        MusicTrack.cue_in_ms,
                        MusicTrack.intro_ms,
                        MusicTrack.mix_out_ms,
                        MusicTrack.cue_out_ms,
                    )
                    .where(MusicTrack.station_id == self.station_id, or_(*conds))
                    .limit(1)
                )
                row = res.first()
                if row:
                    ci, intr, mo, co = row
                    track.cue_in_ms = int(ci or 0)
                    track.intro_ms = int(intr or 0)
                    track.mix_out_ms = int(mo if mo is not None else -1)
                    track.cue_out_ms = int(co if co is not None else -1)
        except Exception as e:
            logger.debug(f"Cue point hydration skipped: {e}")

    async def async_hydrate_index_cue_points(self, index: Optional[int] = None) -> None:
        """Async helper for FastAPI routes/WS handlers before starting playback."""
        target_track = None
        with self._lock:
            idx = (0 if self._current_index < 0 else self._current_index) if index is None else index
            if 0 <= idx < len(self._queue):
                target_track = self._queue[idx]
        if target_track is not None:
            await self.async_hydrate_track_cue_points(target_track)

    def _hydrate_track_cue_points_sync(self, track: TrackData) -> None:
        """Hydrate cue points safely from background engine threads without deadlocking the event loop."""
        loop = getattr(self, "_event_loop", None)
        if loop is None or not loop.is_running():
            return
        try:
            asyncio.get_running_loop()
            # Already on an asyncio event loop thread; skip blocking wait (async callers hydrate beforehand)
            return
        except RuntimeError:
            pass
        try:
            asyncio.run_coroutine_threadsafe(self.async_hydrate_track_cue_points(track), loop).result(timeout=1.5)
        except Exception as e:
            logger.debug(f"Sync cue point hydration skipped: {e}")

    def insert_track(self, filename: str, position: str = "queue_after_current",
                     run_immediately: bool = False, shuffle: bool = False,
                     pause_playlist: bool = False) -> Optional[TrackData]:
        """Insert a track with scheduler-specific options."""
        # For now, we handle single tracks. Shuffling is a no-op until playlist support is added.
        try:
            track = self.add_to_queue(filename)
        except Exception as e:
            logger.error(f"Failed to insert track: {e}")
            return None

        with self._lock:
            # add_to_queue appends to the end. Remove it from the end to re-insert it properly.
            self._queue.pop()
            
            if position == "replace_playlist":
                # Remove everything after current index
                if self._current_index >= 0 and self._current_index < len(self._queue):
                    self._queue = self._queue[:self._current_index + 1]
                else:
                    self._queue.clear()
                    self._current_index = -1
                self._queue.append(track)
                target_index = self._current_index + 1
            elif position == "queue_after_current":
                if self._current_index >= 0 and self._current_index < len(self._queue):
                    self._queue.insert(self._current_index + 1, track)
                    target_index = self._current_index + 1
                else:
                    self._queue.append(track)
                    target_index = 0
            else:
                # insert_at_end
                self._queue.append(track)
                target_index = len(self._queue) - 1

        self._broadcast_status()

        if run_immediately:
            with self._lock:
                self._current_index = target_index - 1
            self.next(0)
        elif not self.get_status().is_playing:
            self.play()

        return track

    def remove_from_queue(self, index: int) -> bool:
        """Remove a track from the queue by index."""
        with self._lock:
            if index < 0 or index >= len(self._queue):
                return False

            if index < self._current_index:
                self._current_index -= 1
            elif index == self._current_index:
                if self._state == PlaybackState.playing:
                    self.next()
                self._current_index = max(0, self._current_index - 1)

            self._queue.pop(index)
            self._broadcast_status()
            self.save_local_queue()
            return True

    def reorder_queue(self, from_index: int, to_index: int) -> bool:
        """Reorder queue (for drag & drop)."""
        with self._lock:
            if not (0 <= from_index < len(self._queue) and
                    0 <= to_index < len(self._queue)):
                return False

            track = self._queue.pop(from_index)
            self._queue.insert(to_index, track)

            if from_index == self._current_index:
                self._current_index = to_index
            elif from_index < self._current_index <= to_index:
                self._current_index -= 1
            elif to_index <= self._current_index < from_index:
                self._current_index += 1

            self._broadcast_status()
            self.save_local_queue()
            return True

    def clear_queue(self):
        """Clear all items from the queue (local + Redis)."""
        with self._lock:
            self._queue.clear()
            self._current_index = -1
            self.stop()
            # Also clear Redis queue
            if self.redis_sync:
                try:
                    self.redis_sync.delete(self.queue_key)
                    logger.info("Redis queue cleared via engine.clear_queue()")
                except Exception as e:
                    logger.error(f"Error clearing Redis queue: {e}")
            self._broadcast_status()
            self.save_local_queue()

    def get_queue(self) -> List[TrackData]:
        """Get a copy of the current queue."""
        with self._lock:
            return list(self._queue)

    # ─── Seek ───────────────────────────────────────────────────

    def seek(self, position: float) -> bool:
        """Seek to a position in seconds."""
        with self._lock:
            if not self._music_player:
                self._position = position
                return True

            # Stop crossfade monitor to prevent interference during seek
            self._stop_crossfade_monitor()

            # Stop current player and restart at new position
            track = self._queue[self._current_index] if 0 <= self._current_index < len(self._queue) else None
            if not track:
                return False

            filepath = self._resolve_path(track.filename)
            if not filepath:
                return False

            # Set seeking flag to prevent _get_music_chunk from advancing track
            self._seeking = True
            try:
                self._music_player.stop()
                self._music_player = PyAVPlayer(filepath, volume=self._volume, seek_position=position)
                self._music_player.start()
                self._position = position
                
                # If playing, adjust _play_start_time so that time.monotonic() - _play_start_time == position
                if self._play_start_time > 0 and self._state == PlaybackState.playing:
                    import time
                    self._play_start_time = time.monotonic() - position
            finally:
                self._seeking = False
                
            # Flush browser audio buffer to prevent stale data
            self._broadcast_command("flush")
            
            # Restart crossfade monitor after seek
            self._start_crossfade_monitor()
                
            return True

    # ─── Volume ─────────────────────────────────────────────────

    def set_volume(self, volume: float):
        """Set volume (0.0 to 1.0)."""
        with self._lock:
            self._volume = max(0.0, min(1.0, volume))
            if self._music_player:
                self._music_player.set_volume(self._volume)
            # Persist to Redis so it survives restarts
            if self.redis_sync:
                try:
                    self.redis_sync.set("engine_volume", str(self._volume))
                except Exception:
                    pass
            self._broadcast_status()

    def get_volume(self) -> float:
        """Get current volume level."""
        return self._volume

    # ─── Status ─────────────────────────────────────────────────

    def get_status(self) -> TrackStatus:
        """Get current playback status."""
        with self._lock:
            position = self._get_position()
            duration = self._duration

            current_track = None
            next_track_name = ""
            if 0 <= self._current_index < len(self._queue):
                current_track = self._queue[self._current_index]
                if self._current_index + 1 < len(self._queue):
                    next_track_name = self._get_track_name(
                        self._queue[self._current_index + 1]
                    )

            # Build queue items list from local queue
            queue_items = [
                QueueItem(
                    id=t.id,
                    artist=t.artist,
                    title=t.title,
                    duration=t.duration,
                    filename=t.filename,
                    is_scheduled=getattr(t, "is_scheduled", False),
                    voice_track_id=t.voice_track_id,
                    file_type=getattr(t, "file_type", "Music") or "Music",
                    color_hex=getattr(t, "color_hex", "#FFFFFF") or "#FFFFFF",
                    intro_ms=getattr(t, "intro_ms", 0) or 0,
                )
                for t in self._queue
            ]
            
            # Fetch pending tracks from Redis and append them to queue_items
            if self.redis_sync:
                try:
                    redis_items = self.redis_sync.lrange(self.queue_key, 0, -1)
                    if redis_items:
                        import json
                        for item_str in redis_items:
                            data = json.loads(item_str)
                            queue_items.append(QueueItem(
                                id=data.get("id", ""),
                                artist=data.get("artist", "Unknown"),
                                title=data.get("title", "Unknown"),
                                duration=data.get("duration", 0.0),
                                filename=data.get("filename", ""),
                                is_scheduled=data.get("is_scheduled", False),
                                file_type=data.get("file_type", "Music"),
                                color_hex=data.get("color_hex", "#FFFFFF"),
                                intro_ms=data.get("intro_ms", 0),
                            ))
                except Exception as e:
                    logger.error(f"Error fetching redis queue for status: {e}")

            if 0 <= self._current_index < len(queue_items):
                if self._current_index + 1 < len(queue_items):
                    nt = queue_items[self._current_index + 1]
                    next_track_name = f"{nt.artist} - {nt.title}"

            return TrackStatus(
                track_name=self._get_track_name(current_track) if current_track else "",
                artist=current_track.artist if current_track else "",
                title=current_track.title if current_track else "",
                duration=duration if duration > 0 else (current_track.duration if current_track else 0),
                position=position,
                volume=self._volume,
                is_playing=self._state == PlaybackState.playing,
                is_paused=self._state == PlaybackState.paused,
                state=self._state,
                engine_state=getattr(self, 'engine_state', 'LOCAL_MODE'),
                relay_mode=getattr(self, '_relay_mode', 'NONE'),
                relay_status=getattr(self, '_relay_status', 'INACTIVE'),
                broadcast_enabled=self.icecast_client.settings.get("broadcast_enabled", False),
                encoders_status=self._get_encoders_status(),
                hls_active=self._get_hls_active(),
                vu_level=self._vu_level,
                vu_left=getattr(self, "_vu_left", self._vu_level),
                vu_right=getattr(self, "_vu_right", self._vu_level),
                clip_detected=getattr(self, "_clip_detected", False),
                momentary_lufs=round(max(-70.0, self._vu_level - 0.7), 1),
                active_carts=[c.get("filename", "") for c in self._cart_players.values()],
                queue_position=self._current_index if self._current_index >= 0 else 0,
                queue_length=len(queue_items),
                current_index=self._current_index,
                next_track=next_track_name,
                queue=queue_items,
                timestamp=time.time()
            )

    def _get_encoders_status(self) -> Dict[str, Any]:
        try:
            from app.services.encoder_manager import get_encoder_manager
            return get_encoder_manager(self.station_id).get_all_statuses()
        except Exception:
            return {}

    def _get_hls_active(self) -> bool:
        try:
            from app.services.hls_streamer import get_hls_streamer
            return get_hls_streamer(self.station_id).is_active()
        except Exception:
            return False

    def _get_position(self) -> float:
        """Get current playback position using wall-clock time (accounting for pauses & cue_in)."""
        if self._state == PlaybackState.playing and self._play_start_time > 0:
            elapsed = (
                (time.monotonic() - self._play_start_time)
                - getattr(self, "_paused_accumulated", 0.0)
                + getattr(self, "_cue_in_offset", 0.0)
            )
            elapsed = max(0.0, elapsed)
            return min(elapsed, self._duration) if self._duration > 0 else elapsed
        return self._position


    def on_status_change(self, callback: Callable[[TrackStatus], None]):
        """Register a callback for status updates."""
        self._status_callbacks.append(callback)

    def _broadcast_status(self):
        """Broadcast current status to all registered callbacks."""
        if hasattr(self, 'save_local_queue'):
            self.save_local_queue()
        status = self.get_status()
        for callback in self._status_callbacks:
            try:
                callback(status)
            except Exception as e:
                logger.error(f"Status callback error: {e}")

    # ─── Cart / Jingle Overlay ──────────────────────────────────

    def play_cart(self, filename: str, duck_volume: Optional[float] = None, pause_playlist: bool = False, fade_duration_ms: int = 0, volume: float = 1.0) -> bool:
        """Play a cart/jingle file as an overlay (mixed into main output).

        Args:
            filename: Path to the audio file
            duck_volume: If set, the main playlist volume will be ducked to this level
                         while the cart is playing. If fade_duration_ms > 0, the ducking
                         will ramp smoothly instead of instantaneously.
            pause_playlist: If True, the main playlist will be paused entirely
            fade_duration_ms: Duration in ms for smooth ducking fade in/out.
                              Only applies when duck_volume is set.
            volume: Output gain multiplier for this cart (default 1.0).
        """
        try:
            path = Path(filename)
            if not path.is_absolute():
                path = Path(settings.audio_dir) / filename
            if not path.exists():
                logger.error(f"Cart file not found: {path}")
                return False

            cart_id = f"cart_{uuid.uuid4().hex[:8]}"
            player = PyAVPlayer(str(path), volume=max(0.0, min(2.0, float(volume))))
            player.start()

            # ─── Extract metadata for reporting ────────────────────────────
            # Determine file_type from the filename/path.
            # If the file is in a known subdirectory, use that as the type.
            # Otherwise default to "Cart".
            file_ext = path.suffix.lstrip(".").lower()
            meta = extract_metadata_pyav(str(path))
            duration = get_audio_duration(str(path))

            # Infer file_type from path structure
            file_type = "Cart"  # Default type for cart wall items
            path_lower = str(path).lower()
            if "/music/" in path_lower or "\\music\\" in path_lower:
                file_type = "Music"
            elif "/jingles/" in path_lower or "\\jingles\\" in path_lower:
                file_type = "Jingle"
            elif "/commercials/" in path_lower or "\\commercials\\" in path_lower:
                file_type = "Commercial"
            elif "/station_id/" in path_lower or "\\station_id\\" in path_lower or "/stationid/" in path_lower:
                file_type = "Station ID"
            elif "/beds/" in path_lower or "\\beds\\" in path_lower:
                file_type = "Bed"
            elif "/voice_tracks/" in path_lower or "\\voice_tracks\\" in path_lower:
                file_type = "Voice Track"

            # Log playback start for Playback Reports (all carts)
            playback_log_id = None
            try:
                playback_logger = get_playback_logger()
                playback_log_id = playback_logger.log_start({
                    "track_id": None,
                    "filename": str(path),
                    "title": meta.get("title", path.stem),
                    "artist": meta.get("artist", "Cart Wall"),
                    "file_type": file_type,
                    "duration": duration,
                })
            except Exception as e:
                logger.error(f"Failed to log cart playback start: {e}")

            # Log royalty event for Music-type carts
            royalty_logged = False
            if file_type == "Music":
                try:
                    from app.services.royalty_logger import get_royalty_logger
                    royalty_logger = get_royalty_logger()
                    royalty_logger.log_playback({
                        "track_id": None,
                        "filename": str(path),
                        "title": meta.get("title", path.stem),
                        "artist": meta.get("artist", "Cart Wall"),
                        "album": meta.get("album", ""),
                        "isrc": meta.get("isrc", ""),
                        "composer": meta.get("composer", ""),
                        "publisher": meta.get("publisher", ""),
                        "file_extension": file_ext,
                        "file_type": file_type,
                        "duration": duration,
                        "played_at": datetime.utcnow(),
                        "duration_played": None,  # Will be updated on cart end
                    })
                    royalty_logged = True
                except Exception as e:
                    logger.error(f"Failed to log cart royalty event: {e}")

            with self._lock:
                self._cart_players[cart_id] = {
                    "player": player,
                    "duck_volume": duck_volume,
                    "pause_playlist": pause_playlist,
                    "fade_duration_ms": fade_duration_ms,
                    "fade_start_time": time.monotonic() if fade_duration_ms > 0 and duck_volume is not None else None,
                    "fade_done": False,
                    # Reporting metadata
                    "playback_log_id": playback_log_id,
                    "file_type": file_type,
                    "file_ext": file_ext,
                    "meta": meta,
                    "duration": duration,
                    "start_time": time.monotonic(),
                    "royalty_logged": royalty_logged,
                }

            logger.info(f"Playing cart: {filename} (type={file_type})")
            return True

        except Exception as e:
            logger.error(f"Failed to play cart {filename}: {e}")
            return False

    def stop_all_carts(self):
        """Stop all currently playing cart/jingle overlays."""
        with self._lock:
            for cart_id, cart_data in list(self._cart_players.items()):
                try:
                    cart_data["player"].stop()
                except Exception:
                    pass
                # Log playback end for Playback Reports
                playback_log_id = cart_data.get("playback_log_id")
                if playback_log_id:
                    try:
                        playback_logger = get_playback_logger()
                        playback_logger.log_end(playback_log_id)
                    except Exception as e:
                        logger.error(f"Failed to log cart playback end on stop_all: {e}")
            self._cart_players.clear()
            self._cart_buffers.clear()
            logger.info("All carts stopped")

    # ─── TTS Announcement ───────────────────────────────────────

    def play_tts_announcement(self, wav_path: str, config: Optional[dict] = None) -> bool:
        """
        Play a Time & Temp TTS announcement using the cart overlay system.
        
        This method:
        1. Uses the cart overlay system (play_cart) to play the TTS WAV
        2. The cart system handles ducking automatically via duck_volume
        3. Plays the bed music (if configured) as a separate cart
        4. Cleans up the temp WAV file after playback
        
        Args:
            wav_path: Path to the TTS-generated WAV file
            config: Optional TTS config dict with ducking/bed settings
        
        Returns:
            True if the announcement was queued successfully
        """
        try:
            path = Path(wav_path)
            if not path.exists():
                logger.error(f"TTS WAV file not found: {wav_path}")
                return False
            
            # Load TTS config for ducking/bed settings if not provided
            if config is None:
                try:
                    from app.database import get_session_sync
                    from app.services.tts_announcer import load_tts_config
                    
                    session_maker = get_session_sync()
                    import asyncio
                    try:
                        loop = asyncio.get_running_loop()
                        async def _load_config():
                            async with session_maker() as session:
                                return await load_tts_config(session)
                        config = asyncio.run_coroutine_threadsafe(_load_config(), loop).result(timeout=10)
                    except RuntimeError:
                        async def _load_config():
                            async with session_maker() as session:
                                return await load_tts_config(session)
                        config = asyncio.run(_load_config())
                except Exception as e:
                    logger.warning(f"Could not load TTS config, using defaults: {e}")
                    config = {
                        "bed_filepath": None,
                        "bed_volume": 0.3,
                        "ducking_level": 0.2,
                        "fade_duration_ms": 200,
                    }
            
            ducking_level = config.get("ducking_level", 0.2)
            bed_filepath = config.get("bed_filepath")
            bed_volume = config.get("bed_volume", 0.3)
            fade_duration_ms = config.get("fade_duration_ms", 200)
            
            # 1. Play bed music first if configured (as a cart overlay)
            if bed_filepath:
                bed_path = Path(bed_filepath)
                if not bed_path.is_absolute():
                    bed_path = Path(settings.audio_dir) / bed_filepath
                if bed_path.exists():
                    logger.info(f"Playing TTS bed music: {bed_path} (vol={bed_volume})")
                    self.play_cart(str(bed_path), duck_volume=1.0, volume=bed_volume)
                else:
                    logger.warning(f"TTS bed file not found: {bed_path}")
            
            # 2. Play the TTS WAV as a cart overlay with ducking
            # The cart system will automatically duck the main music to ducking_level
            # with a smooth fade in/out using fade_duration_ms
            logger.info(f"Playing TTS announcement via cart system: {wav_path} (duck={ducking_level}, fade={fade_duration_ms}ms)")
            success = self.play_cart(str(path), duck_volume=ducking_level, fade_duration_ms=fade_duration_ms)
            
            if not success:
                logger.error(f"Failed to play TTS announcement via cart: {wav_path}")
                return False
            
            # 3. Schedule cleanup of temp WAV file after a delay
            import threading
            def _cleanup_tts_file():
                import time
                # Wait long enough for the TTS to finish playing
                # The cart system handles ducking/restoration automatically
                time.sleep(30)  # Max TTS duration
                try:
                    if os.path.exists(wav_path):
                        os.unlink(wav_path)
                        logger.debug(f"Deleted temp TTS file: {wav_path}")
                except Exception as e:
                    logger.warning(f"Failed to delete temp TTS file: {e}")
            
            cleanup_thread = threading.Thread(target=_cleanup_tts_file, daemon=True)
            cleanup_thread.start()
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to play TTS announcement {wav_path}: {e}")
            return False

    # ─── Microphone ─────────────────────────────────────────────

    def mic_on(self):
        """
        Activate microphone.
        Browser sends PCM data via WebSocket, which is buffered and mixed.
        Ducking: music volume is lowered to configured ducking level.
        """
        with self._lock:
            if not self._mic_enabled:
                logger.warning("Microphone activation ignored: mic module is disabled")
                return
            if not self._mic_active:
                while not self._mic_buffer.empty():
                    try:
                        self._mic_buffer.get_nowait()
                    except queue_module.Empty:
                        break
                self._mic_raw_buffer.clear()
                self._mic_active = True
                self._original_volume = self._volume
                self._volume = self._original_volume * self._mic_ducking_level
                if self._music_player:
                    self._music_player.set_volume(self._volume)
                self._broadcast_command("flush")
                self._start_mic_bed()
                logger.info(f"Microphone activated, ducking volume to {self._volume:.2f}")

    def mic_off(self):
        """
        Deactivate microphone.
        Stops buffering mic audio and restores music volume.
        """
        with self._lock:
            if not self._mic_active:
                return

            # Restore music volume
            if self._music_player:
                self._music_player.set_volume(self._original_volume)
            self._volume = self._original_volume

            # Clear mic buffer
            while not self._mic_buffer.empty():
                try:
                    self._mic_buffer.get_nowait()
                except queue_module.Empty:
                    break
            self._mic_raw_buffer.clear()

            self._mic_active = False
            self._begin_mic_bed_fade_out()
            logger.info("MIC deactivated, volume restored")

    def _resolve_safe_bed_path(self, filename: Optional[str]) -> Optional[Path]:
        if not filename:
            return None
        base_dir = Path(settings.audio_dir).resolve()
        candidate = Path(filename)
        if ".." in candidate.parts:
            return None
        resolved = candidate.resolve() if candidate.is_absolute() else (base_dir / candidate).resolve()
        try:
            resolved.relative_to(base_dir)
        except ValueError:
            return None
        return resolved if resolved.exists() else None

    def _start_mic_bed(self):
        if not self._mic_bed_enabled or not self._mic_bed_filename:
            return
        bed_path = self._resolve_safe_bed_path(self._mic_bed_filename)
        if not bed_path:
            logger.warning(f"Mic bed file not found or invalid: {self._mic_bed_filename}")
            return
        if self._mic_bed_player is not None:
            try:
                self._mic_bed_player.stop()
            except Exception:
                pass
        player = PyAVPlayer(str(bed_path), volume=self._mic_bed_volume)
        player.start()
        self._mic_bed_player = player
        self._mic_bed_fading_out = False
        self._mic_bed_current_vol = self._mic_bed_volume

    def _begin_mic_bed_fade_out(self):
        if self._mic_bed_player is None:
            return
        if self._mic_bed_fade_out_ms <= 0:
            try:
                self._mic_bed_player.stop()
            except Exception:
                pass
            self._mic_bed_player = None
            self._mic_bed_fading_out = False
            return
        chunks = max(1, int(self._mic_bed_fade_out_ms / (CHUNK_DURATION * 1000)))
        self._mic_bed_fade_step = max(0.001, self._mic_bed_current_vol / chunks)
        self._mic_bed_fading_out = True

    def _mix_mic_bed(self, mixed: np.ndarray) -> np.ndarray:
        """Mix looping microphone bed and handle smooth fade-out on mic_off."""
        player = self._mic_bed_player
        if player is None:
            return mixed
        try:
            if self._mic_bed_fading_out:
                self._mic_bed_current_vol = max(0.0, self._mic_bed_current_vol - self._mic_bed_fade_step)
                player.set_volume(self._mic_bed_current_vol)
                if self._mic_bed_current_vol <= 0.001:
                    player.stop()
                    self._mic_bed_player = None
                    self._mic_bed_fading_out = False
                    return mixed

            bed_chunk = player.read_chunk(CHUNK_FRAMES)
            if bed_chunk is not None and len(bed_chunk) > 0:
                if len(bed_chunk) < len(mixed):
                    padded = np.zeros(len(mixed), dtype=np.float32)
                    padded[: len(bed_chunk)] = bed_chunk.astype(np.float32)
                    mixed += padded
                else:
                    mixed += bed_chunk[: len(mixed)].astype(np.float32)
            elif player.is_eos():
                player.stop()
                if self._mic_active and not self._mic_bed_fading_out:
                    bed_path = self._resolve_safe_bed_path(self._mic_bed_filename)
                    if bed_path:
                        looped = PyAVPlayer(str(bed_path), volume=self._mic_bed_current_vol)
                        looped.start()
                        self._mic_bed_player = looped
                    else:
                        self._mic_bed_player = None
                else:
                    self._mic_bed_player = None
        except Exception as e:
            logger.debug(f"Mic bed mix error: {e}")
        return mixed

    def is_mic_active(self) -> bool:
        """Check if microphone is currently active."""
        return self._mic_active

    def push_mic_audio(self, pcm_data: bytes):
        """
        Push PCM audio data from browser to the mic buffer.
        Called from the WebSocket handler when binary data arrives.
        """
        if not self._mic_active:
            return

        try:
            # Don't block if queue is full - drop oldest
            if self._mic_buffer.full():
                try:
                    self._mic_buffer.get_nowait()
                except queue_module.Empty:
                    pass
            self._mic_buffer.put_nowait(pcm_data)
        except Exception as e:
            logger.error(f"Error handling mic audio: {e}")

    def update_mic_settings(self, settings: Dict[str, Any]):
        """Update global microphone settings."""
        should_turn_off = False
        with self._lock:
            if "enabled" in settings:
                self._mic_enabled = bool(settings["enabled"])
                if not self._mic_enabled and self._mic_active:
                    should_turn_off = True
            if "ducking_level" in settings:
                self._mic_ducking_level = float(settings["ducking_level"])
                # If mic is already active, update volume immediately
                if self._mic_active:
                    self._volume = self._original_volume * self._mic_ducking_level
                    if self._music_player:
                        self._music_player.set_volume(self._volume)
                    
            if "mic_amplifier" in settings:
                self._mic_amplifier = float(settings["mic_amplifier"])
            if "bed_enabled" in settings:
                self._mic_bed_enabled = bool(settings["bed_enabled"])
            if "bed_filename" in settings:
                self._mic_bed_filename = settings["bed_filename"]
            if "bed_volume" in settings:
                self._mic_bed_volume = float(settings["bed_volume"])
            if "bed_fade_out_ms" in settings:
                self._mic_bed_fade_out_ms = int(settings["bed_fade_out_ms"])

            logger.info(
                f"Microphone settings updated: enabled={self._mic_enabled}, ducking={self._mic_ducking_level}, "
                f"amp={self._mic_amplifier}, bed_enabled={self._mic_bed_enabled}"
            )
        if should_turn_off:
            self.mic_off()

    # ─── Silence Detector ───────────────────────────────────────

    def set_silence_settings(self, settings: Dict[str, Any]):
        """Update silence detector settings at runtime."""
        with self._lock:
            self._sd_enabled = bool(settings.get("enabled", False))
            self._sd_length_sec = int(settings.get("length_sec", 120))
            self._sd_threshold_db = float(settings.get("threshold_db", -70.0))
            self._sd_action = str(settings.get("action", "play_next_track"))
            self._sd_aux_playlist_id = settings.get("aux_playlist_id")
            self._sd_always_load_aux_if_empty = bool(settings.get("always_load_aux_if_empty", False))
            self._sd_shuffle_aux_before_insert = bool(settings.get("shuffle_aux_before_insert", False))
            self._sd_detect_when_paused = bool(settings.get("detect_when_paused", False))
            self._sd_detect_when_stopped = bool(settings.get("detect_when_stopped", False))
            
            # Pre-calculate chunks needed for silence detection
            chunk_duration_sec = CHUNK_DURATION  # ~0.023s per chunk
            self._sd_chunks_needed = int(self._sd_length_sec / chunk_duration_sec)
            
            # Reset silence counter on settings change
            self._sd_silence_chunks = 0
            self._sd_triggered = False
            
            logger.info(
                f"Silence detector settings updated: enabled={self._sd_enabled}, "
                f"length={self._sd_length_sec}s, threshold={self._sd_threshold_db}dB, "
                f"action={self._sd_action}"
            )

    def _check_silence(self, vu_level: float):
        """Check if silence has been detected and trigger action if needed.
        Called from the audio stream loop on every chunk (~23ms)."""
        if not self._sd_enabled:
            self._sd_silence_chunks = 0
            self._sd_triggered = False
            return

        # If stopped, detect silence if detect_when_stopped is enabled.
        # This allows all actions (play_next_track, repeat_playlist, load_auxiliary_playlist)
        # to work when the queue is empty and nothing is playing.
        if self._state == PlaybackState.stopped:
            if not self._sd_detect_when_stopped:
                self._sd_silence_chunks = 0
                self._sd_triggered = False
                return
            # Treat stopped as "silent" (VU = -120dB) so the counter can accumulate
            vu_level = -120.0
        
        if self._state == PlaybackState.paused and not self._sd_detect_when_paused:
            self._sd_silence_chunks = 0
            self._sd_triggered = False
            return

        # Don't detect silence if mic is active (user is talking)
        if self._mic_active:
            self._sd_silence_chunks = 0
            self._sd_triggered = False
            return

        # Check if VU is below threshold
        if vu_level < self._sd_threshold_db:
            self._sd_silence_chunks += 1
        else:
            # Audio detected - reset counter
            self._sd_silence_chunks = 0
            self._sd_triggered = False
            return

        # Check if we've exceeded the silence duration
        if self._sd_silence_chunks >= self._sd_chunks_needed and not self._sd_triggered:
            self._sd_triggered = True
            self._sd_silence_chunks = 0
            logger.warning(
                f"Silence detected! VU={vu_level:.1f}dB < threshold={self._sd_threshold_db}dB "
                f"for {self._sd_length_sec}s. Triggering action: {self._sd_action}"
            )
            self._execute_silence_action()

    def _execute_silence_action(self):
        """Execute the configured silence detection action."""
        action = self._sd_action
        logger.info(f"Executing silence action: {action}")

        if action == "play_next_track":
            # Skip to next track in queue
            self.next(2000)

        elif action == "repeat_playlist":
            # Restart the current playlist from the beginning
            with self._lock:
                if self._queue:
                    self._current_index = -1
            self.next(2000)

        elif action == "load_auxiliary_playlist":
            # Load auxiliary playlist if configured
            aux_id = self._sd_aux_playlist_id
            if aux_id:
                try:
                    # Import here to avoid circular imports
                    from app.database import get_session_sync
                    from app.services.playlist_service import get_playlist_tracks

                    async def _load_aux_async():
                        """Run in the main event loop to avoid loop attachment errors."""
                        session_maker = get_session_sync()
                        async with session_maker() as session:
                            tracks = await get_playlist_tracks(session, aux_id)

                        if tracks:
                            with self._lock:
                                # Replace the current queue with the auxiliary playlist
                                self._queue.clear()
                                self._current_index = -1
                                for t in tracks:
                                    self.add_to_queue(
                                        filename=t["filename"],
                                        artist=t.get("artist"),
                                        title=t.get("title"),
                                    )

                            # Force play the new playlist immediately
                            self.stop(0)
                            self.play()

                            logger.info(f"Loaded {len(tracks)} tracks from auxiliary playlist and started playback")
                        else:
                            logger.warning(f"Auxiliary playlist {aux_id} is empty or not found")

                    # Schedule the async coroutine on the main event loop (uvicorn's loop)
                    # so that asyncpg connections work correctly (they were created in that loop).
                    if self._main_loop and self._main_loop.is_running():
                        future = asyncio.run_coroutine_threadsafe(
                            _load_aux_async(), self._main_loop
                        )
                        future.add_done_callback(
                            lambda f: logger.error(
                                f"Error loading auxiliary playlist: {f.exception()}"
                            ) if f.exception() else None
                        )
                    else:
                        logger.error("Main event loop not available, cannot load auxiliary playlist")
                except Exception as e:
                    logger.error(f"Failed to load auxiliary playlist: {e}")
            else:
                logger.warning("Silence action is 'load_auxiliary_playlist' but no aux_playlist_id configured")

    # ─── DTMF Manager ───────────────────────────────────────────

    def init_dtmf_manager(self, input_url: Optional[str] = None):
        """
        Inicializa y arranca el DTMFManager.

        Crea la instancia del DTMFManager si no existe, y la inicia
        con la URL de stream remoto opcional.

        Args:
            input_url: URL del stream remoto para detectar tonos DTMF
        """
        if self.dtmf_manager is None:
            self.dtmf_manager = DTMFManager()
        self.dtmf_manager.start(input_url=input_url)
        logger.info(f"DTMFManager iniciado (input_url={input_url})")

    def stop_dtmf_manager(self):
        """Detiene el DTMFManager de forma ordenada."""
        if self.dtmf_manager is not None:
            self.dtmf_manager.stop()
            logger.info("DTMFManager detenido")

    def start_dtmf_input(self, url: str):
        """
        Inicia o cambia la fuente de audio remota para detección DTMF.

        Args:
            url: URL del stream remoto (ej. "http://nacional.stream:8000/live")
        """
        if self.dtmf_manager is None:
            self.init_dtmf_manager(url)
        else:
            self.dtmf_manager.start_input(url)

    def stop_dtmf_input(self):
        """Detiene la fuente de audio remota para detección DTMF."""
        if self.dtmf_manager is not None:
            self.dtmf_manager.stop_input()

    def register_dtmf_event(self, event_id: str, sequence: str):
        """
        Registra una secuencia DTMF para ser detectada.

        Args:
            event_id: ID del evento del scheduler
            sequence: Secuencia DTMF (ej. "*45#", "123A")
        """
        if self.dtmf_manager is None:
            logger.warning("DTMFManager no inicializado — no se puede registrar secuencia")
            return
        self.dtmf_manager.register_sequence(event_id, sequence)

    def unregister_dtmf_event(self, event_id: str):
        """
        Elimina una secuencia DTMF registrada.

        Args:
            event_id: ID del evento a eliminar
        """
        if self.dtmf_manager is not None:
            self.dtmf_manager.unregister_sequence(event_id)

    def get_dtmf_stats(self) -> dict:
        """Retorna estadísticas del sistema DTMF."""
        if self.dtmf_manager is None:
            return {"running": False, "message": "DTMFManager no inicializado"}
        return self.dtmf_manager.get_stats()

    # ─── Cleanup ────────────────────────────────────────────────

    def cleanup(self):
        """Clean up all resources."""
        self._stop_crossfade_monitor()
        self._stop_audio_streaming()

        if self._mic_active:
            self.mic_off()

        self.stop_all_carts()

        if self._music_player:
            self._music_player.stop()
            self._music_player = None

        if self._next_player:
            self._next_player.stop()
            self._next_player = None

        # Save local queue state to radio_local_queue (avoid duplicating into radio_queue).
        self.save_local_queue()

        logger.info("Engine cleaned up and active queue saved to Redis")


# Per-station engine registry
_engines: dict[int, RadioEngine] = {}


def get_engine(station_id: int = 1) -> RadioEngine:
    """Get or create the RadioEngine instance for a given station_id."""
    if station_id not in _engines:
        eng = RadioEngine(station_id=station_id)
        try:
            eng._main_loop = asyncio.get_running_loop()
        except RuntimeError:
            pass
        _engines[station_id] = eng
    return _engines[station_id]

