"""
Music Library Scanner Service.

Scans directories for audio files, extracts metadata using Mutagen,
and stores/updates entries in the PostgreSQL database via SQLAlchemy.

Inspired by ALOM Music Library functionality:
- Scans folders recursively
- Extracts ID3/FLAC/OGG/WMA/MP4 tags
- Detects duration, bitrate, sample rate
- Supports custom user fields
- Can be scheduled via the scheduler system
"""

import hashlib
import logging
import mimetypes
import os
import re
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Set, Tuple
import unicodedata

import mutagen
from mutagen.asf import ASF
from mutagen.easyid3 import EasyID3
from mutagen.flac import FLAC
from mutagen.mp3 import MP3
from mutagen.mp4 import MP4
from mutagen.oggvorbis import OggVorbis
from mutagen.wave import WAVE
from sqlalchemy import select, or_, and_, func, case, exists
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.models import MusicTrack, TrackTag

logger = logging.getLogger(__name__)

# Supported audio extensions and their Mutagen types
SUPPORTED_EXTENSIONS = {
    ".mp3": MP3,
    ".flac": FLAC,
    ".ogg": OggVorbis,
    ".wav": WAVE,
    ".m4a": MP4,
    ".aac": MP4,
    ".opus": OggVorbis,
    ".wma": ASF,
}

# Video containers supported only when they carry a valid decodable audio stream
VIDEO_AUDIO_EXTENSIONS = {
    ".mp4", ".avi", ".webm", ".flv", ".mkv", ".mpg", ".mpeg",
    ".dat", ".wmv", ".divx", ".vob", ".m4v", ".mov",
}

ALL_SUPPORTED_EXTENSIONS = set(SUPPORTED_EXTENSIONS.keys()) | VIDEO_AUDIO_EXTENSIONS


def probe_media_audio_metadata(file_path: Path) -> Optional[dict]:
    """
    Probe a video/multimedia container with PyAV and extract audio metadata.
    Returns None if the file has no valid decodable audio stream (e.g. silent video or non-media .dat).
    """
    import av

    container = None
    for meta_encoding in ("utf-8", "latin-1"):
        try:
            container = av.open(str(file_path), metadata_encoding=meta_encoding)
            break
        except UnicodeError:
            continue
        except Exception:
            return None

    if container is None:
        return None

    try:
        audio_streams = [s for s in container.streams if s.type == "audio"]
        if not audio_streams:
            return None

        stream = audio_streams[0]
        # Verify at least one audio frame can be decoded (filters out corrupt/non-media .dat or empty streams)
        decoded_any = False
        try:
            for frame in container.decode(stream):
                if frame is not None:
                    decoded_any = True
                    break
        except Exception:
            return None

        if not decoded_any:
            return None

        duration = 0.0
        if stream.duration and stream.time_base:
            duration = float(stream.duration * stream.time_base)
        elif container.duration:
            duration = float(container.duration / av.time_base)

        tags = {str(k).lower(): str(v).strip() for k, v in (container.metadata or {}).items() if v}
        date_val = tags.get("date") or tags.get("year") or ""

        return {
            "artist": tags.get("artist") or tags.get("album_artist") or "Unknown Artist",
            "title": tags.get("title") or file_path.stem,
            "album": tags.get("album", ""),
            "year": date_val[:4],
            "genre": tags.get("genre", ""),
            "comment": tags.get("comment", ""),
            "track_number": 0,
            "duration": max(0.0, duration),
            "bitrate": int(stream.bit_rate or container.bit_rate or 0),
            "sample_rate": int(stream.rate or 0),
            "channels": int(stream.channels or 2),
            "bpm": 0.0,
            "rating": 0,
            "waveform_peaks": [0.0] * 100,
        }
    finally:
        try:
            container.close()
        except Exception:
            pass


def detect_cue_points(filepath: str, threshold_db: float = -45.0) -> tuple[int, int]:
    """
    Detect leading and trailing silence using PyAV + NumPy.
    Returns (cue_in_ms, cue_out_ms). cue_out_ms is -1 if detection fails.
    """
    import av
    import numpy as np

    threshold_linear = 10.0 ** (threshold_db / 20.0)
    cue_in_ms = 0
    cue_out_ms = -1
    found_start = False
    last_active_ms = 0
    total_samples = 0
    sample_rate = 44100

    try:
        with av.open(filepath) as container:
            audio_streams = [s for s in container.streams if s.type == "audio"]
            if not audio_streams:
                return 0, -1
            stream = audio_streams[0]
            sample_rate = stream.rate or 44100
            resampler = av.AudioResampler(format="flt", layout="mono", rate=sample_rate)

            for frame in container.decode(stream):
                for r_frame in resampler.resample(frame):
                    arr = r_frame.to_ndarray().reshape(-1)
                    if arr.size == 0:
                        continue
                    active_idx = np.flatnonzero(np.abs(arr) >= threshold_linear)
                    if active_idx.size > 0:
                        if not found_start:
                            first_sample = total_samples + int(active_idx[0])
                            cue_in_ms = int((first_sample / sample_rate) * 1000)
                            found_start = True
                        last_sample = total_samples + int(active_idx[-1])
                        last_active_ms = int((last_sample / sample_rate) * 1000)
                    total_samples += arr.size

        if found_start and last_active_ms > cue_in_ms:
            cue_out_ms = last_active_ms
        return cue_in_ms, cue_out_ms
    except Exception as e:
        logger.debug(f"Auto-trim failed for {filepath}: {e}")
        return 0, -1


def compute_file_hash(filepath: str) -> str:
    """Compute SHA-256 hex digest of a file using 64KB streaming chunks."""
    h = hashlib.sha256()
    with open(filepath, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


class LibraryScanner:
    """
    Scans directories for audio files and manages the music library database.
    
    Usage:
        scanner = LibraryScanner(db_session)
        result = await scanner.scan_directory("/music/library")
    """

    SCAN_BATCH_SIZE = 50

    def __init__(self, db: AsyncSession):
        self.db = db
        self._total = 0
        self._scanned = 0
        self._added = 0
        self._updated = 0
        self._errors = 0

    async def scan_directory(
        self,
        path: str,
        recursive: bool = True,
        file_types: Optional[List[str]] = None,
        force_rescan: bool = False,
    ) -> dict:
        """
        Scan a directory for audio files and add/update them in the library.
        
        Args:
            path: Directory path to scan
            recursive: Whether to scan subdirectories
            file_types: List of file extensions to include (e.g., [".mp3", ".flac"])
            force_rescan: Re-extract metadata even if file size and hash are already recorded
            
        Returns:
            dict with scan results: scanned, added, updated, errors
        """
        if file_types is None:
            file_types = sorted(ALL_SUPPORTED_EXTENSIONS)

        scan_path = Path(path)
        if not scan_path.exists():
            return {
                "status": "error",
                "scanned": 0,
                "added": 0,
                "updated": 0,
                "errors": 0,
                "message": f"Path does not exist: {path}",
            }

        scanned = 0
        added = 0
        updated = 0
        errors = 0

        import asyncio

        def _collect_audio_files() -> List[Path]:
            collected: List[Path] = []
            iterator = scan_path.rglob("*") if recursive else scan_path.iterdir()
            for f in iterator:
                if recursive and any(part.startswith(".") for part in f.parts):
                    continue
                if f.name == ".DS_Store" or f.name.startswith("._"):
                    continue
                if f.is_file() and f.suffix.lower() in file_types:
                    collected.append(f)
            return collected

        # Collect all audio files off the event loop
        audio_files = await asyncio.to_thread(_collect_audio_files)
        self._total = len(audio_files)
        self._scanned = 0
        self._added = 0
        self._updated = 0
        self._errors = 0

        logger.info(f"Found {len(audio_files)} audio files in {path}")

        # Process each file with periodic batch commits so progress survives restarts
        try:
            for idx, file_path in enumerate(audio_files, start=1):
                try:
                    result = await self._process_file(file_path, force_rescan=force_rescan)
                    scanned += 1
                    if result == "added":
                        added += 1
                    elif result == "updated":
                        updated += 1
                except asyncio.CancelledError:
                    raise
                except Exception as e:
                    errors += 1
                    logger.error(f"Error processing {file_path}: {e}")

                self._scanned = scanned
                self._added = added
                self._updated = updated
                self._errors = errors

                if idx % self.SCAN_BATCH_SIZE == 0:
                    await self.db.commit()

            await self.db.commit()
        except asyncio.CancelledError:
            logger.info(f"Library scan cancelled at {scanned}/{self._total}; committing current batch...")
            try:
                await self.db.commit()
            except Exception as e:
                logger.warning(f"Failed to commit partial library scan batch: {e}")
            raise

        return {
            "status": "success",
            "scanned": scanned,
            "added": added,
            "updated": updated,
            "errors": errors,
            "message": f"Scanned {scanned} files: {added} added, {updated} updated, {errors} errors",
        }

    async def _process_file(self, file_path: Path, force_rescan: bool = False) -> str:
        """
        Process a single audio file: extract metadata and upsert into database.
        
        Returns: "added", "updated", or "skipped"
        """
        import asyncio
        abs_path = str(file_path.absolute())
        stat = await asyncio.to_thread(file_path.stat)

        # Check if file already exists in database
        existing = await self._find_by_path(abs_path)

        # Incremental skip: unchanged file already indexed with silence trim & hash
        if (
            not force_rescan
            and existing is not None
            and existing.file_size == stat.st_size
            and existing.silence_trimmed
            and getattr(existing, "file_hash", None)
        ):
            return "skipped"

        # Extract metadata off the event loop (for video containers, reject files without audio)
        ext = file_path.suffix.lower()
        if ext in VIDEO_AUDIO_EXTENSIONS:
            metadata = await asyncio.to_thread(probe_media_audio_metadata, file_path)
            if metadata is None:
                return "skipped_no_audio"
        else:
            metadata = await asyncio.to_thread(self._extract_metadata, file_path)

        # Auto-detect cue_in_ms / cue_out_ms (silence trim) off the event loop
        if not existing or not existing.silence_trimmed:
            cue_in_ms, cue_out_ms = await asyncio.to_thread(
                detect_cue_points, abs_path
            )
            metadata["cue_in_ms"] = cue_in_ms
            metadata["cue_out_ms"] = cue_out_ms
            metadata["silence_trimmed"] = True

        # Incremental SHA-256: compute ONLY for new tracks or tracks missing file_hash
        if not existing or not getattr(existing, "file_hash", None):
            try:
                metadata["file_hash"] = await asyncio.to_thread(compute_file_hash, abs_path)
            except Exception as e:
                logger.debug(f"Could not hash {abs_path}: {e}")

        if existing:
            # Preserve already-analyzed BPM and waveform_peaks
            if existing.bpm_detected or (existing.bpm or 0.0) > 0:
                metadata.pop("bpm", None)
            if existing.waveform_peaks:
                metadata.pop("waveform_peaks", None)

            # Update existing entry
            for key, value in metadata.items():
                setattr(existing, key, value)
            existing.file_size = stat.st_size
            existing.date_modified = datetime.utcnow()
            return "updated"
        else:
            # Create new entry
            track = MusicTrack(
                filepath=abs_path,
                filename=file_path.name,
                file_extension=file_path.suffix.lower(),
                file_size=stat.st_size,
                **metadata,
            )
            self.db.add(track)
            return "added"

    def _extract_metadata(self, file_path: Path) -> dict:
        """
        Extract metadata from an audio file using Mutagen.
        
        Returns a dict of MusicTrack-compatible fields.
        """
        metadata = {
            "artist": "Unknown Artist",
            "title": file_path.stem,
            "album": "",
            "year": "",
            "genre": "",
            "comment": "",
            "track_number": 0,
            "duration": 0.0,
            "bitrate": 0,
            "sample_rate": 0,
            "channels": 2,
            "bpm": 0.0,
            "rating": 0,
            "waveform_peaks": [],
        }

        try:
            ext = file_path.suffix.lower()
            audio_class = SUPPORTED_EXTENSIONS.get(ext)

            if audio_class is None:
                return metadata

            audio = audio_class(str(file_path))

            # Duration
            if hasattr(audio, "info") and hasattr(audio.info, "length"):
                metadata["duration"] = float(audio.info.length)

            # Bitrate
            if hasattr(audio, "info") and hasattr(audio.info, "bitrate"):
                metadata["bitrate"] = int(audio.info.bitrate)

            # Sample rate
            if hasattr(audio, "info") and hasattr(audio.info, "sample_rate"):
                metadata["sample_rate"] = int(audio.info.sample_rate)

            # Channels
            if hasattr(audio, "info") and hasattr(audio.info, "channels"):
                metadata["channels"] = int(audio.info.channels)

            # Tags - handle different tag formats
            if isinstance(audio, MP3):
                self._extract_mp3_tags(audio, metadata)
            elif isinstance(audio, FLAC):
                self._extract_vorbis_tags(audio, metadata)
            elif isinstance(audio, OggVorbis):
                self._extract_vorbis_tags(audio, metadata)
            elif isinstance(audio, MP4):
                self._extract_mp4_tags(audio, metadata)
            elif isinstance(audio, ASF):
                self._extract_asf_tags(audio, metadata)

            # Generate waveform peaks (skip for large scans to avoid slowdown)
            # Waveform generation decodes the entire audio file, which is very slow
            # for large libraries. We skip it here and provide a flat waveform.
            # A separate endpoint can generate waveforms on demand.
            metadata["waveform_peaks"] = [0.0] * 100

        except Exception as e:
            logger.warning(f"Could not extract metadata from {file_path}: {e}")

        return metadata

    def _extract_mp3_tags(self, audio: MP3, metadata: dict) -> None:
        """Extract ID3 tags from MP3 file."""
        try:
            easy = EasyID3(str(audio.filename))
            self._set_if_exists(metadata, "artist", easy, "artist")
            self._set_if_exists(metadata, "title", easy, "title")
            self._set_if_exists(metadata, "album", easy, "album")
            self._set_if_exists(metadata, "genre", easy, "genre")
            self._set_if_exists(metadata, "comment", easy, "comment")

            # Year
            if "date" in easy:
                metadata["year"] = str(easy["date"][0])[:4]
            elif "year" in easy:
                metadata["year"] = str(easy["year"][0])[:4]

            # Track number
            if "tracknumber" in easy:
                try:
                    metadata["track_number"] = int(easy["tracknumber"][0].split("/")[0])
                except (ValueError, IndexError):
                    pass
        except Exception:
            pass

    def _extract_vorbis_tags(self, audio, metadata: dict) -> None:
        """Extract Vorbis comments from FLAC/OGG file."""
        if not hasattr(audio, "tags") or audio.tags is None:
            return

        self._set_if_exists(metadata, "artist", audio.tags, "artist")
        self._set_if_exists(metadata, "title", audio.tags, "title")
        self._set_if_exists(metadata, "album", audio.tags, "album")
        self._set_if_exists(metadata, "genre", audio.tags, "genre")
        self._set_if_exists(metadata, "comment", audio.tags, "description")

        if "date" in audio.tags:
            metadata["year"] = str(audio.tags["date"][0])[:4]

        if "tracknumber" in audio.tags:
            try:
                metadata["track_number"] = int(audio.tags["tracknumber"][0].split("/")[0])
            except (ValueError, IndexError):
                pass

    def _extract_mp4_tags(self, audio: MP4, metadata: dict) -> None:
        """Extract tags from M4A/AAC file."""
        if not hasattr(audio, "tags") or audio.tags is None:
            return

        if "\xa9ART" in audio.tags:
            metadata["artist"] = str(audio.tags["\xa9ART"][0])
        if "\xa9nam" in audio.tags:
            metadata["title"] = str(audio.tags["\xa9nam"][0])
        if "\xa9alb" in audio.tags:
            metadata["album"] = str(audio.tags["\xa9alb"][0])
        if "\xa9gen" in audio.tags:
            metadata["genre"] = str(audio.tags["\xa9gen"][0])
        if "\xa9day" in audio.tags:
            metadata["year"] = str(audio.tags["\xa9day"][0])[:4]
        if "trkn" in audio.tags:
            try:
                metadata["track_number"] = int(audio.tags["trkn"][0][0])
            except (ValueError, IndexError):
                pass

    def _extract_asf_tags(self, audio: ASF, metadata: dict) -> None:
        """Extract metadata tags from WMA/ASF file."""
        tags = getattr(audio, "tags", None)
        if not tags:
            return

        def _first_str(key: str) -> str:
            vals = tags.get(key)
            if not vals:
                return ""
            val = getattr(vals[0], "value", vals[0])
            return str(val).strip()

        title = _first_str("Title")
        if title:
            metadata["title"] = title
        author = _first_str("Author")
        album_artist = _first_str("WM/AlbumArtist")
        if author:
            metadata["artist"] = author
        elif album_artist:
            metadata["artist"] = album_artist
        if album_artist:
            metadata["album_artist"] = album_artist
        album = _first_str("WM/AlbumTitle")
        if album:
            metadata["album"] = album
        genre = _first_str("WM/Genre")
        if genre:
            metadata["genre"] = genre
        year = _first_str("WM/Year")
        if year:
            metadata["year"] = year[:4]
        desc = _first_str("Description")
        if desc:
            metadata["comment"] = desc
        trkn = _first_str("WM/TrackNumber")
        if trkn:
            try:
                metadata["track_number"] = int(trkn.split("/")[0])
            except (ValueError, IndexError):
                pass

    @staticmethod
    def _set_if_exists(metadata: dict, key: str, tags, tag_key: str) -> None:
        """Set a metadata field if the tag key exists."""
        if tag_key in tags and tags[tag_key]:
            metadata[key] = str(tags[tag_key][0])

    async def _find_by_path(self, filepath: str) -> Optional[MusicTrack]:
        """Find a track by its filepath."""
        result = await self.db.execute(
            select(MusicTrack).where(MusicTrack.filepath == filepath)
        )
        return result.scalar_one_or_none()

    @staticmethod
    def _normalize_search_tokens(text: str) -> List[str]:
        """Strip accents, lowercase, and split on whitespace/punctuation separators."""
        if not text:
            return []
        normalized = unicodedata.normalize("NFD", text)
        normalized = "".join(c for c in normalized if unicodedata.category(c) != "Mn").lower()
        return [t for t in re.split(r"[\s\-_.,/()\[\]!'\"&]+", normalized) if t]

    @staticmethod
    def _unaccent_col(col):
        """Lowercase and strip common accents on a SQL column expression."""
        return func.translate(
            func.lower(func.coalesce(col, "")),
            "áéíóúàèìòùâêîôûäëïöüñç",
            "aeiouaeiouaeiouaeiounc",
        )

    async def search_tracks(
        self,
        query: str = "",
        artist: Optional[str] = None,
        title: Optional[str] = None,
        genre: Optional[str] = None,
        tags: Optional[List[str]] = None,
        page: int = 1,
        page_size: int = 50,
        station_id: int = 1,
    ) -> Tuple[List[MusicTrack], int]:
        """
        Search tracks by ID3 metadata, filename, filepath, and tags with relevance ranking.
        
        Returns (tracks, total_count).
        """
        stmt = select(MusicTrack).options(selectinload(MusicTrack.tags))
        conditions = [MusicTrack.station_id == station_id]
        words: List[str] = []

        if query:
            words = self._normalize_search_tokens(query)
            word_conditions = []
            for word in words:
                like_pattern = f"%{word}%"
                tag_match = exists().where(
                    and_(
                        TrackTag.track_id == MusicTrack.id,
                        self._unaccent_col(TrackTag.name).like(like_pattern),
                    )
                )
                word_conditions.append(
                    or_(
                        self._unaccent_col(MusicTrack.artist).like(like_pattern),
                        self._unaccent_col(MusicTrack.title).like(like_pattern),
                        self._unaccent_col(MusicTrack.album).like(like_pattern),
                        self._unaccent_col(MusicTrack.album_artist).like(like_pattern),
                        self._unaccent_col(MusicTrack.genre).like(like_pattern),
                        self._unaccent_col(MusicTrack.year).like(like_pattern),
                        self._unaccent_col(MusicTrack.filename).like(like_pattern),
                        self._unaccent_col(MusicTrack.filepath).like(like_pattern),
                        tag_match,
                    )
                )
            if word_conditions:
                conditions.append(and_(*word_conditions))

        if artist:
            artist_tokens = self._normalize_search_tokens(artist)
            for token in artist_tokens:
                pat = f"%{token}%"
                conditions.append(
                    or_(
                        self._unaccent_col(MusicTrack.artist).like(pat),
                        self._unaccent_col(MusicTrack.album_artist).like(pat),
                        self._unaccent_col(MusicTrack.filename).like(pat),
                    )
                )
        if title:
            for token in self._normalize_search_tokens(title):
                pat = f"%{token}%"
                conditions.append(
                    or_(
                        self._unaccent_col(MusicTrack.title).like(pat),
                        self._unaccent_col(MusicTrack.filename).like(pat),
                    )
                )
        if genre:
            for token in self._normalize_search_tokens(genre):
                conditions.append(self._unaccent_col(MusicTrack.genre).like(f"%{token}%"))
        if tags:
            for tag_name in tags:
                tag_subq = select(TrackTag.track_id).where(TrackTag.name == tag_name)
                conditions.append(MusicTrack.id.in_(tag_subq))

        if conditions:
            stmt = stmt.where(*conditions)

        # Efficient SQL count
        count_stmt = select(func.count(MusicTrack.id)).where(*conditions)
        total = int((await self.db.execute(count_stmt)).scalar() or 0)

        # Relevance ordering: prioritize ID3 title/artist and filename over parent folders
        order_clauses = []
        if words:
            prefix_pat = f"{words[0]}%"
            primary_match = and_(
                *[
                    or_(
                        self._unaccent_col(MusicTrack.title).like(f"%{w}%"),
                        self._unaccent_col(MusicTrack.artist).like(f"%{w}%"),
                        self._unaccent_col(MusicTrack.filename).like(f"%{w}%"),
                    )
                    for w in words
                ]
            )
            prefix_match = or_(
                self._unaccent_col(MusicTrack.title).like(prefix_pat),
                self._unaccent_col(MusicTrack.artist).like(prefix_pat),
                self._unaccent_col(MusicTrack.filename).like(prefix_pat),
            )
            secondary_match = and_(
                *[
                    or_(
                        self._unaccent_col(MusicTrack.album).like(f"%{w}%"),
                        self._unaccent_col(MusicTrack.album_artist).like(f"%{w}%"),
                        self._unaccent_col(MusicTrack.genre).like(f"%{w}%"),
                    )
                    for w in words
                ]
            )
            relevance_rank = case(
                (and_(primary_match, prefix_match), 0),
                (primary_match, 1),
                (secondary_match, 2),
                else_=3,
            )
            order_clauses.append(relevance_rank.asc())

        order_clauses.extend([MusicTrack.artist.asc(), MusicTrack.title.asc(), MusicTrack.filename.asc()])

        offset = (page - 1) * page_size
        stmt = stmt.order_by(*order_clauses).offset(offset).limit(page_size)

        result = await self.db.execute(stmt)
        tracks = list(result.scalars().all())

        return tracks, total

    async def get_track_by_id(self, track_id: str) -> Optional[MusicTrack]:
        """Get a single track by its ID."""
        result = await self.db.execute(
            select(MusicTrack)
            .options(selectinload(MusicTrack.tags))
            .where(MusicTrack.id == track_id)
        )
        return result.scalar_one_or_none()

    async def update_track_playcount(self, track_id: str) -> None:
        """Increment playcount and update last_played timestamp."""
        track = await self.get_track_by_id(track_id)
        if track:
            track.playcount += 1
            track.last_played = datetime.utcnow()
            await self.db.commit()

    async def get_statistics(self) -> dict:
        """Get library statistics (total tracks, total duration, etc.)."""
        result = await self.db.execute(select(MusicTrack))
        all_tracks = list(result.scalars().all())

        total_tracks = len(all_tracks)
        total_duration = sum(t.duration for t in all_tracks)
        total_size = sum(t.file_size for t in all_tracks)
        total_playcount = sum(t.playcount for t in all_tracks)

        # Genre distribution
        genres = {}
        for t in all_tracks:
            if t.genre:
                genres[t.genre] = genres.get(t.genre, 0) + 1

        return {
            "total_tracks": total_tracks,
            "total_duration_seconds": total_duration,
            "total_size_bytes": total_size,
            "total_playcount": total_playcount,
            "genre_distribution": genres,
        }
