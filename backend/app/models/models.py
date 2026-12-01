"""
SQLAlchemy ORM models for Cloud Radio ALOM.

Inspired by ALOM data structures:
- MusicTrack: Core music library entry with metadata, playcount, tags
- TrackTag: Flexible tagging system (NEW, TEST, genre tags, etc.)
- SchedulerEvent: Persistent scheduled events
- CartWallConfig: Cart wall button configurations
- PlaylistHistory: Log of played tracks (for reports)
- TimeTempConfig: Configuration for Time & Temp TTS announcements
"""

import uuid
from datetime import datetime, timezone
from typing import List, Optional

from sqlalchemy import (
    Column, String, Float, Integer, Boolean, DateTime,
    ForeignKey, Text, Table, UniqueConstraint, Index,
    ARRAY, Enum as SAEnum,
)
from sqlalchemy.orm import relationship, Mapped, mapped_column

from app.database import Base


def generate_uuid() -> str:
    """Generate a UUID string for primary keys."""
    return str(uuid.uuid4())


class StationDB(Base):
    """Multi-tenant radio station definition (id=1, slug='default' auto-created)."""
    __tablename__ = "stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(512), default="")
    genre: Mapped[str] = mapped_column(String(128), default="Various")
    logo_url: Mapped[str] = mapped_column(String(512), default="")
    icecast_mount: Mapped[str] = mapped_column(String(128), default="/live")
    hls_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class UserStationDB(Base):
    """Per-station RBAC assignment linking operators to specific stations."""
    __tablename__ = "user_stations"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    role: Mapped[str] = mapped_column(String(32), default="operator")

    __table_args__ = (
        UniqueConstraint("user_id", "station_id", name="uq_user_stations_user_station"),
    )


class MusicTrack(Base):
    """
    Core music library track entry.
    
    Stores metadata, play statistics, and processing flags
    (similar to ALOM Music Library + Track Tool data).
    """
    __tablename__ = "music_tracks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    filepath: Mapped[str] = mapped_column(String(1024), nullable=False, index=True)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    file_extension: Mapped[str] = mapped_column(String(10), nullable=False)
    file_size: Mapped[int] = mapped_column(Integer, default=0)
    
    # Core metadata (from tags)
    artist: Mapped[str] = mapped_column(String(512), default="Unknown Artist", index=True)
    title: Mapped[str] = mapped_column(String(512), default="Unknown Title", index=True)
    album: Mapped[str] = mapped_column(String(512), default="")
    year: Mapped[str] = mapped_column(String(10), default="")
    genre: Mapped[str] = mapped_column(String(128), default="", index=True)
    comment: Mapped[str] = mapped_column(Text, default="")
    track_number: Mapped[int] = mapped_column(Integer, default=0)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    bitrate: Mapped[int] = mapped_column(Integer, default=0)
    sample_rate: Mapped[int] = mapped_column(Integer, default=0)
    channels: Mapped[int] = mapped_column(Integer, default=2)
    bpm: Mapped[float] = mapped_column(Float, default=0.0)
    rating: Mapped[int] = mapped_column(Integer, default=0)
    category: Mapped[str] = mapped_column(String(16), default="A", index=True)
    weight: Mapped[int] = mapped_column(Integer, default=100)
    rotation_tier: Mapped[str] = mapped_column(String(16), default="standard")
    file_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, index=True, default=None)
    
    # ALOM-specific fields
    language: Mapped[str] = mapped_column(String(64), default="")
    gender: Mapped[str] = mapped_column(String(32), default="")  # Male/Female/Other
    publisher: Mapped[str] = mapped_column(String(256), default="")
    album_artist: Mapped[str] = mapped_column(String(512), default="")
    composer: Mapped[str] = mapped_column(String(256), default="")
    isrc: Mapped[str] = mapped_column(String(32), default="")
    copyright_info: Mapped[str] = mapped_column(String(256), default="")
    
    # Custom user fields (ALOM supports up to 5)
    user_field_1: Mapped[str] = mapped_column(String(256), default="")
    user_field_2: Mapped[str] = mapped_column(String(256), default="")
    user_field_3: Mapped[str] = mapped_column(String(256), default="")
    user_field_4: Mapped[str] = mapped_column(String(256), default="")
    user_field_5: Mapped[str] = mapped_column(String(256), default="")
    
    # Play statistics (like ALOM playcount/last played)
    playcount: Mapped[int] = mapped_column(Integer, default=0)
    last_played: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    date_added: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    date_modified: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    
    # Track Tool markers (intro, outro, mix points, etc.)
    intro_start: Mapped[float] = mapped_column(Float, default=0.0)
    intro_end: Mapped[float] = mapped_column(Float, default=0.0)
    outro_start: Mapped[float] = mapped_column(Float, default=0.0)
    outro_end: Mapped[float] = mapped_column(Float, default=0.0)
    fade_in_ms: Mapped[int] = mapped_column(Integer, default=-1)  # -1 = use default
    fade_out_ms: Mapped[int] = mapped_column(Integer, default=-1)
    mix_point_ms: Mapped[int] = mapped_column(Integer, default=-1)
    mix_start_ms: Mapped[int] = mapped_column(Integer, default=-1)
    cue_in_ms: Mapped[int] = mapped_column(Integer, default=0)
    intro_ms: Mapped[int] = mapped_column(Integer, default=0)
    mix_out_ms: Mapped[int] = mapped_column(Integer, default=-1)
    cue_out_ms: Mapped[int] = mapped_column(Integer, default=-1)
    hook_in_ms: Mapped[int] = mapped_column(Integer, default=-1)
    hook_out_ms: Mapped[int] = mapped_column(Integer, default=-1)
    # Teaser hooks (Float seconds, nullable). If None, defaults to first third of duration.
    hook_in: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=None)
    hook_out: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=None)
    voice_ins_ms: Mapped[int] = mapped_column(Integer, default=-1)
    playback_level: Mapped[float] = mapped_column(Float, default=0.0)  # dB adjustment
    
    # Processing flags
    is_normalized: Mapped[bool] = mapped_column(Boolean, default=False)
    normalization_lufs: Mapped[float] = mapped_column(Float, default=0.0)
    integrated_lufs: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=None)
    silence_trimmed: Mapped[bool] = mapped_column(Boolean, default=False)
    mix_point_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    bpm_detected: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Visualization
    waveform_peaks: Mapped[Optional[List[float]]] = mapped_column(ARRAY(Float), nullable=True)
    
    # Dayparting (ALOM feature)
    dayparting_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    dayparting_hours: Mapped[str] = mapped_column(String(168), default="")  # 24h x 7 days bitmask
    
    # Start/end dates (for seasonal content)
    start_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    disabled: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # File type reference (like ALOM file types: Commercial, Jingle, etc.)
    file_type_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("file_types.id"), nullable=True)
    
    # Relationships
    tags: Mapped[List["TrackTag"]] = relationship(
        "TrackTag", back_populates="track", cascade="all, delete-orphan"
    )
    file_type: Mapped[Optional["FileType"]] = relationship("FileType", back_populates="tracks")
    
    __table_args__ = (
        UniqueConstraint("station_id", "filepath", name="uq_music_tracks_station_filepath"),
        Index("idx_music_tracks_artist_title", "artist", "title"),
        Index("idx_music_tracks_genre_artist", "genre", "artist"),
        Index("idx_music_tracks_last_played", "last_played"),
        Index("idx_music_tracks_playcount", "playcount"),
    )


class FormatClock(Base):
    """Hourly Format Clock definition for Intelligent Auto-DJ."""
    __tablename__ = "format_clocks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    hour_of_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True, index=True)  # 0-23 or None (default)
    slots_json: Mapped[str] = mapped_column(Text, default='["A","B","A","C"]')
    backtiming_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TrackTag(Base):
    """
    Flexible tagging system for music tracks.
    
    Like ALOM tags (NEW, TEST, etc.) that can be used
    for filtering in Playlist Generator and Search.
    """
    __tablename__ = "track_tags"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    track_id: Mapped[str] = mapped_column(String(36), ForeignKey("music_tracks.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str] = mapped_column(String(64), nullable=False)
    
    track: Mapped["MusicTrack"] = relationship("MusicTrack", back_populates="tags")
    
    __table_args__ = (
        UniqueConstraint("track_id", "name", name="uq_track_tag"),
        Index("idx_track_tag_name", "name"),
    )


class FileType(Base):
    """
    File type definitions (like ALOM file types).
    
    Examples: Music, Commercial, Jingle, Station ID, Voice Track, etc.
    Each file type can have custom crossfade, color, and amplification settings.
    """
    __tablename__ = "file_types"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    identifier: Mapped[str] = mapped_column(String(64), default="")
    color_hex: Mapped[str] = mapped_column(String(7), default="#FFFFFF")
    amp_db: Mapped[float] = mapped_column(Float, default=0.0)
    
    # Crossfade overrides
    fade_in_ms: Mapped[int] = mapped_column(Integer, default=-1)
    fade_out_ms: Mapped[int] = mapped_column(Integer, default=-1)
    mix_point_ms: Mapped[int] = mapped_column(Integer, default=-1)
    override_previous_mix: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Behavior flags
    treat_as_music: Mapped[bool] = mapped_column(Boolean, default=True)
    treat_as_voice: Mapped[bool] = mapped_column(Boolean, default=False)
    include_in_report: Mapped[bool] = mapped_column(Boolean, default=True)
    do_not_send_title: Mapped[bool] = mapped_column(Boolean, default=False)
    do_not_update_playcount: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Relationships
    tracks: Mapped[List["MusicTrack"]] = relationship("MusicTrack", back_populates="file_type")


class SchedulerEventDB(Base):
    """
    Persistent scheduler event (like ALOM scheduler).
    
    Stores events that run at specific times/days to play tracks,
    generate playlists, insert ads, change volume, etc.
    """
    __tablename__ = "scheduler_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(256), default="")
    group_name: Mapped[str] = mapped_column(String(128), default="")
    
    # Action
    action: Mapped[str] = mapped_column(String(64), nullable=False)  # play, stop, generate, setvol, say_time_temp, etc.
    filename: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    command_params: Mapped[str] = mapped_column(Text, default="")  # Additional params as JSON
    
    # Schedule
    hour: Mapped[int] = mapped_column(Integer, default=0)
    minute: Mapped[int] = mapped_column(Integer, default=0)
    second: Mapped[int] = mapped_column(Integer, default=0)
    days_of_week: Mapped[str] = mapped_column(String(7), default="1111111")  # Sun=0..Sat=6
    
    # One-time scheduled datetime (for exact date/time events like ads)
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, index=True)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    intro_file: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    outro_file: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    
    # Repeat
    repeat_interval_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    repeat_count: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    
    # Options (like ALOM event options)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    overlay: Mapped[bool] = mapped_column(Boolean, default=False)
    insert_position: Mapped[str] = mapped_column(String(32), default="queue_after_current")
    run_immediately: Mapped[bool] = mapped_column(Boolean, default=False)
    pause_playlist: Mapped[bool] = mapped_column(Boolean, default=False)
    playlist_volume: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    shuffle_before_insert: Mapped[bool] = mapped_column(Boolean, default=False)
    do_not_run_if_stopped: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Expiration
    expiration_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    expiration_action: Mapped[str] = mapped_column(String(16), default="")  # delete, disable
    
    # Trigger type: "time" (basado en reloj) o "dtmf" (disparado por tono)
    trigger_type: Mapped[str] = mapped_column(String(8), default="time", index=True)
    # Secuencia DTMF esperada (solo si trigger_type == "dtmf")
    dtmf_sequence: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, default=None)
    # Campos legacy (mantenidos para compatibilidad con migraciones)
    dtmf_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    dtmf_only: Mapped[bool] = mapped_column(Boolean, default=False)
    
    # Metadata
    sort_order: Mapped[int] = mapped_column(Integer, default=0, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to RSS feeds that target this event
    rss_feeds: Mapped[List["RssFeed"]] = relationship(
        "RssFeed", back_populates="target_event", foreign_keys="RssFeed.target_event_id"
    )
    
    __table_args__ = (
        Index("idx_scheduler_events_time", "hour", "minute"),
        Index("idx_scheduler_events_group", "group_name"),
        Index("idx_scheduler_events_enabled_trigger", "enabled", "trigger_type"),
    )


class CartWallConfig(Base):
    """
    Cart wall button configuration (like ALOM Cart Wall).
    
    Stores the grid layout and assigned audio files for each cell.
    """
    __tablename__ = "cart_wall_configs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), default="Cart Wall")
    rows: Mapped[int] = mapped_column(Integer, default=5)
    columns: Mapped[int] = mapped_column(Integer, default=5)
    
    # Cells stored as JSON array
    cells: Mapped[str] = mapped_column(Text, default="[]")
    
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class PlaylistHistory(Base):
    """
    Log of played tracks (like ALOM report data).
    
    Used for generating playcount reports and "last played" tracking.
    """
    __tablename__ = "playlist_history"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    track_id: Mapped[Optional[str]] = mapped_column(String(36), ForeignKey("music_tracks.id"), nullable=True)
    filepath: Mapped[str] = mapped_column(String(1024), nullable=False)
    artist: Mapped[str] = mapped_column(String(512), default="")
    title: Mapped[str] = mapped_column(String(512), default="")
    album: Mapped[str] = mapped_column(String(512), default="")
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    played_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    listeners: Mapped[int] = mapped_column(Integer, default=0)
    
    __table_args__ = (
        Index("idx_playlist_history_played_at", "played_at"),
        Index("idx_playlist_history_track", "track_id"),
    )


class QueueItemDB(Base):
    """
    Persistent playback queue (survives server restarts).
    
    Stores the current playlist queue so it's preserved
    when the server restarts or the page is reloaded.
    """
    __tablename__ = "queue_items"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, index=True)
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    artist: Mapped[str] = mapped_column(String(512), default="Unknown Artist")
    title: Mapped[str] = mapped_column(String(512), default="Unknown Title")
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    is_scheduled: Mapped[bool] = mapped_column(Boolean, default=False)
    voice_track_id: Mapped[str] = mapped_column(String(36), ForeignKey("voice_tracks.id", ondelete="SET NULL"), nullable=True)
    vt_filename: Mapped[str] = mapped_column(String(1024), nullable=True)
    vt_intro_overlap: Mapped[float] = mapped_column(Float, default=0.0)
    vt_outro_overlap: Mapped[float] = mapped_column(Float, default=0.0)


class PlaylistDB(Base):
    """
    A saved playlist.
    
    Stores named, persistent playlists that can be loaded into the queue.
    """
    __tablename__ = "playlists"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    description: Mapped[str] = mapped_column(Text, default="")
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    is_smart: Mapped[bool] = mapped_column(Boolean, default=False)
    rules_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationships
    tracks: Mapped[List["PlaylistTrackDB"]] = relationship(
        "PlaylistTrackDB", back_populates="playlist", cascade="all, delete-orphan",
        order_by="PlaylistTrackDB.position"
    )


class PlaylistTrackDB(Base):
    """
    A track within a saved playlist.
    
    Stores the ordered list of tracks for each playlist.
    """
    __tablename__ = "playlist_tracks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    playlist_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("playlists.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0)
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    artist: Mapped[str] = mapped_column(String(512), default="Unknown Artist")
    title: Mapped[str] = mapped_column(String(512), default="Unknown Title")
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    voice_track_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, default=None)
    vt_filename: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True, default=None)
    vt_intro_overlap: Mapped[float] = mapped_column(Float, default=0.0)
    vt_outro_overlap: Mapped[float] = mapped_column(Float, default=0.0)
    segue_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)

    # Relationships
    playlist: Mapped["PlaylistDB"] = relationship("PlaylistDB", back_populates="tracks")

    __table_args__ = (
        Index("idx_playlist_tracks_playlist_position", "playlist_id", "position"),
    )


class PlaybackLog(Base):
    """
    Log of individual track playback events for reporting/auditing.
    
    Each time a track (Music, Commercial, Jingle, etc.) starts playing,
    a record is created. When the track ends or is skipped, duration_played
    is updated with the actual seconds that were played.
    """
    __tablename__ = "playback_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    track_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), default="Unknown Title")
    artist: Mapped[str] = mapped_column(String(512), default="Unknown Artist")
    file_type: Mapped[str] = mapped_column(String(64), default="Music")
    played_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    duration_played: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    __table_args__ = (
        Index("idx_playback_logs_played_at", "played_at"),
        Index("idx_playback_logs_file_type", "file_type"),
        Index("idx_playback_logs_artist_title", "artist", "title"),
    )


class AppSetting(Base):
    """
    Application settings key/value store (like ALOM Options), scoped per station.
    """
    __tablename__ = "app_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    key: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    value: Mapped[str] = mapped_column(Text, default="")
    description: Mapped[str] = mapped_column(String(512), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    __table_args__ = (
        UniqueConstraint("station_id", "key", name="uq_app_settings_station_key"),
    )


class User(Base):
    """
    User account for access control (RBAC).

    ID=1 is the Master Admin (inmutable, full_access=true).
    full_access bypasses all individual permission checks.
    """
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    pin_hash: Mapped[str] = mapped_column(String(256), default="")  # For Lock Screen (quick PIN unlock)
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False)
    full_access: Mapped[bool] = mapped_column(Boolean, default=False)  # Bypasses all permission checks
    is_default: Mapped[bool] = mapped_column(Boolean, default=False)  # Auto-login user
    is_locked: Mapped[bool] = mapped_column(Boolean, default=False)   # UI locked state
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # ── Settings permissions ──
    manage_users: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_settings: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_dsp: Mapped[bool] = mapped_column(Boolean, default=False)

    # ── Content permissions ──
    manage_library: Mapped[bool] = mapped_column(Boolean, default=False)
    manage_playlists: Mapped[bool] = mapped_column(Boolean, default=False)
    manage_cartwall: Mapped[bool] = mapped_column(Boolean, default=False)
    manage_scheduler: Mapped[bool] = mapped_column(Boolean, default=False)

    # ── Cabina permissions ──
    playback_control: Mapped[bool] = mapped_column(Boolean, default=False)
    edit_queue: Mapped[bool] = mapped_column(Boolean, default=False)
    use_mic: Mapped[bool] = mapped_column(Boolean, default=False)
    run_now_scheduler: Mapped[bool] = mapped_column(Boolean, default=False)

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=datetime.utcnow, onupdate=datetime.utcnow
    )

    @property
    def permissions(self) -> dict:
        return {
            "manage_users": self.manage_users,
            "edit_settings": self.edit_settings,
            "edit_dsp": self.edit_dsp,
            "manage_library": self.manage_library,
            "manage_playlists": self.manage_playlists,
            "manage_cartwall": self.manage_cartwall,
            "manage_scheduler": self.manage_scheduler,
            "playback_control": self.playback_control,
            "edit_queue": self.edit_queue,
            "use_mic": self.use_mic,
            "run_now_scheduler": self.run_now_scheduler,
        }


class VoiceTrackDB(Base):
    """
    Voice Track entry for delayed live announcements.
    """
    __tablename__ = "voice_tracks"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    intro_overlap: Mapped[float] = mapped_column(Float, default=0.0)
    outro_overlap: Mapped[float] = mapped_column(Float, default=0.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)
    assigned_artist: Mapped[str] = mapped_column(String(512), default="")
    assigned_title: Mapped[str] = mapped_column(String(512), default="")
    # FK directa a playlist_tracks para persistencia robusta
    playlist_track_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("playlist_tracks.id", ondelete="SET NULL"), nullable=True, default=None, index=True
    )


class TeaserDB(Base):
    """
    Persisted teaser record.
    
    Stores metadata about generated teasers so they can be browsed,
    previewed, and deleted from the UI.
    """
    __tablename__ = "teasers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    duration: Mapped[float] = mapped_column(Float, default=0.0)
    track_count: Mapped[int] = mapped_column(Integer, default=0)
    tracks_json: Mapped[str] = mapped_column(Text, default="[]")  # JSON array of {artist, title}
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("users.id"), nullable=True)


class DSPConfigDB(Base):
    """
    DSP (Digital Signal Processing) configuration persisted in DB.
    Stores the full effects chain config as JSON so it survives restarts.
    """
    __tablename__ = "dsp_config"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    config_json: Mapped[str] = mapped_column(Text, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class TimeTempConfig(Base):
    """
    Configuration for the Time & Temperature TTS Announcer.
    
    Stores API keys, coordinates, TTS voice settings, and audio mixing params.
    Auto-created with defaults on first use (singleton pattern).
    All fields are modifiable via API/UI.
    """
    __tablename__ = "time_temp_config"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    
    # ── OpenWeatherMap ──
    openweather_api_key: Mapped[str] = mapped_column(String(256), default="")
    city_name: Mapped[str] = mapped_column(String(128), default="Cobán")
    lat: Mapped[float] = mapped_column(Float, default=15.4708)
    lon: Mapped[float] = mapped_column(Float, default=-90.3711)
    units: Mapped[str] = mapped_column(String(16), default="metric")  # metric, imperial, standard
    lang: Mapped[str] = mapped_column(String(8), default="es")
    
    # ── Feature toggle ──
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    
    # ── Template (phrase with placeholders) ──
    template: Mapped[str] = mapped_column(String(512), default="It is %H%:%M% and the temperature is %T% degrees")
    template_translation: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, default=None)
    
    # ── Piper TTS Settings ──
    tts_voice: Mapped[str] = mapped_column(String(64), default="es_ES-carlfm-x_low")

    tts_speed: Mapped[float] = mapped_column(Float, default=1.0)  # length_scale multiplier
    tts_noise_scale: Mapped[float] = mapped_column(Float, default=0.667)
    tts_noise_w: Mapped[float] = mapped_column(Float, default=0.8)
    tts_length_scale: Mapped[float] = mapped_column(Float, default=1.0)
    
    # ── Bed Music (cama musical) ──
    bed_filepath: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True, default=None)
    bed_volume: Mapped[float] = mapped_column(Float, default=0.3)
    
    # ── Ducking & Mixing ──
    ducking_level: Mapped[float] = mapped_column(Float, default=0.2)  # Main track volume during TTS
    fade_duration_ms: Mapped[int] = mapped_column(Integer, default=200)  # Fade in/out ramp
    
    # ── Metadata ──
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class RssFeed(Base):
    """
    RSS Feed configuration for automatic podcast/news fetching.

    Stores user-configured RSS sources. The RSS Fetcher worker polls
    each enabled feed at its configured interval, downloads new episodes,
    indexes them into the music library, and optionally updates the
    target scheduler event's filename to point to the latest episode.

    Retention policy: only the most recent episode is kept on disk.
    When a new episode is downloaded, the previous audio file and its
    database record are deleted before indexing the new one.
    """
    __tablename__ = "rss_feeds"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    url: Mapped[str] = mapped_column(String(2048), nullable=False)

    # Optional link to a scheduler event — when a new episode is fetched,
    # the event's filename is updated to point to the latest audio file.
    target_event_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("scheduler_events.id", ondelete="SET NULL"),
        nullable=True, default=None, index=True
    )

    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    check_interval_minutes: Mapped[int] = mapped_column(Integer, default=60)

    # Anti-repetition: last processed item GUID
    last_fetched_item_guid: Mapped[Optional[str]] = mapped_column(String(512), nullable=True, default=None)

    # Audit trail
    last_fetch_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, default=None)  # "success" | "error"
    last_fetch_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    last_fetch_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True, default=None)

    # File type category for indexing: "News" or "Podcast"
    file_type: Mapped[str] = mapped_column(String(32), default="Podcast")

    # Path to the currently stored audio file on disk
    current_filepath: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True, default=None)

    # Metadata
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)

    # Relationship to scheduler event (optional)
    target_event: Mapped[Optional["SchedulerEventDB"]] = relationship(
        "SchedulerEventDB", back_populates="rss_feeds", foreign_keys=[target_event_id]
    )

    __table_args__ = (
        Index("idx_rss_feeds_enabled", "enabled"),
        Index("idx_rss_feeds_last_fetch_at", "last_fetch_at"),
    )


class ListenerSnapshot(Base):
    """Periodic Icecast audience telemetry snapshot."""
    __tablename__ = "listener_snapshots"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    recorded_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
    listeners: Mapped[int] = mapped_column(Integer, default=0)
    peak_listeners: Mapped[int] = mapped_column(Integer, default=0)
    mount: Mapped[str] = mapped_column(String(128), default="/stream")
    current_track: Mapped[str] = mapped_column(String(512), default="")


class BroadcastEncoderDB(Base):
    """Multi-Encoder streaming output configuration (Icecast 2 / Shoutcast v2)."""
    __tablename__ = "broadcast_encoders"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    protocol: Mapped[str] = mapped_column(String(32), default="icecast2")
    host: Mapped[str] = mapped_column(String(256), default="icecast")
    port: Mapped[int] = mapped_column(Integer, default=8000)
    mount: Mapped[str] = mapped_column(String(128), default="/live")
    password: Mapped[str] = mapped_column(String(256), default="hackme")
    codec: Mapped[str] = mapped_column(String(16), default="mp3")
    bitrate: Mapped[int] = mapped_column(Integer, default=128)
    metadata_template: Mapped[str] = mapped_column(String(256), default="%artist - %title")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class SongRequestDB(Base):
    """Listener song request queue with moderation status."""
    __tablename__ = "song_requests"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    track_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True)
    artist: Mapped[str] = mapped_column(String(256), default="")
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    requester_name: Mapped[str] = mapped_column(String(128), default="Listener")
    message: Mapped[str] = mapped_column(String(512), default="")
    status: Mapped[str] = mapped_column(String(24), default="pending", index=True)
    ip_address: Mapped[str] = mapped_column(String(64), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)


class AuditLogDB(Base):
    """Operational & broadcast audit trail."""
    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    username: Mapped[str] = mapped_column(String(64), default="system", index=True)
    action: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    target: Mapped[str] = mapped_column(String(256), default="")
    details: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, index=True)
