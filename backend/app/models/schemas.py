"""
Pydantic schemas for Cloud Radio ALOM API.

Defines request/response models for all API endpoints.
"""

from datetime import datetime
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from enum import Enum


# ─── Playback State & Status ─────────────────────────────────────────────

class PlaybackState(str, Enum):
    """Playback state enum."""
    playing = "playing"
    paused = "paused"
    stopped = "stopped"


class QueueItem(BaseModel):
    """A single item in the playback queue."""
    id: str = ""
    artist: str = "Unknown Artist"
    title: str = "Unknown Title"
    duration: float = 0.0
    filename: str = ""
    is_scheduled: bool = False
    voice_track_id: Optional[str] = None
    vt_filename: Optional[str] = None
    vt_intro_overlap: float = 0.0
    vt_outro_overlap: float = 0.0
    file_type: str = "Music"
    color_hex: str = "#FFFFFF"
    intro_ms: int = 0

    class Config:
        from_attributes = True


class QueueResponse(BaseModel):
    """Full queue state response."""
    queue: List[QueueItem] = []
    current_index: int = 0


class TrackStatus(BaseModel):
    """Current playback status."""
    track_name: str = ""
    artist: str = ""
    title: str = ""
    duration: float = 0.0
    position: float = 0.0
    volume: float = 1.0
    is_playing: bool = False
    is_paused: bool = False
    state: PlaybackState = PlaybackState.stopped
    engine_state: str = "LOCAL_MODE"
    relay_mode: str = "NONE"
    relay_status: str = "INACTIVE"
    broadcast_enabled: bool = False
    encoders_status: Dict[str, Any] = {}
    hls_active: bool = False
    vu_level: float = -60.0
    vu_left: float = -60.0
    vu_right: float = -60.0
    clip_detected: bool = False
    momentary_lufs: float = -60.0
    active_carts: List[str] = []
    queue_position: int = 0
    queue_length: int = 0
    current_index: int = -1
    next_track: str = ""
    queue: List[QueueItem] = []
    timestamp: float = 0.0


# ─── Request Schemas ─────────────────────────────────────────────────────

class AddToQueueRequest(BaseModel):
    """Request to add a track to the queue."""
    filename: str
    artist: str = ""
    title: str = ""
    duration: float = 0.0


class SetVolumeRequest(BaseModel):
    """Request to set playback volume."""
    volume: float = Field(..., ge=0.0, le=1.0)


class ReorderQueueRequest(BaseModel):
    """Request to reorder the queue (drag & drop)."""
    from_index: int
    to_index: int


class CartPlayRequest(BaseModel):
    """Request to play a cart/jingle overlay."""
    filename: str


class SeekRequest(BaseModel):
    """Request to seek to a position in the current track."""
    position: float = Field(..., ge=0.0)


class SchedulerEvent(BaseModel):
    """Scheduler event schema used by the in-memory scheduler."""
    id: str = ""
    name: str = ""
    action: str = "play"
    filename: Optional[str] = None
    hour: int = 0
    minute: int = 0
    second: int = 0
    days_of_week: List[int] = []
    scheduled_at: Optional[datetime] = None
    end_date: Optional[datetime] = None
    intro_file: Optional[str] = None
    outro_file: Optional[str] = None
    repeat_interval_min: Optional[int] = None
    repeat_count: Optional[int] = None
    enabled: bool = True
    overlay: bool = False
    playlist_volume: Optional[float] = None
    do_not_run_if_stopped: bool = False
    run_immediately: bool = False
    pause_playlist: bool = False
    shuffle_before_insert: bool = False
    insert_position: str = "queue_after_current"
    # ─── DTMF fields ────────────────────────────────────────────
    trigger_type: str = "time"          # "time" | "dtmf"
    dtmf_sequence: Optional[str] = None # Secuencia esperada (ej. "*45#")


# ─── Music Track ─────────────────────────────────────────────────────────

class TrackTagSchema(BaseModel):
    id: str = ""
    track_id: str = ""
    name: str

    class Config:
        from_attributes = True


class MusicTrackBase(BaseModel):
    filepath: str
    filename: str = ""
    file_extension: str = ""
    file_size: int = 0
    artist: str = "Unknown Artist"
    title: str = "Unknown Title"
    album: str = ""
    year: str = ""
    genre: str = ""
    comment: str = ""
    track_number: int = 0
    duration: float = 0.0
    bitrate: int = 0
    sample_rate: int = 0
    channels: int = 2
    bpm: float = 0.0
    rating: int = 0
    category: str = "A"
    weight: int = 100
    rotation_tier: str = "standard"
    language: str = ""
    gender: str = ""
    publisher: str = ""
    album_artist: str = ""
    composer: str = ""
    copyright_info: str = ""
    user_field_1: str = ""
    user_field_2: str = ""
    user_field_3: str = ""
    user_field_4: str = ""
    user_field_5: str = ""
    playcount: int = 0
    last_played: Optional[datetime] = None
    intro_start: float = 0.0
    intro_end: float = 0.0
    outro_start: float = 0.0
    outro_end: float = 0.0
    fade_in_ms: int = -1
    fade_out_ms: int = -1
    mix_point_ms: int = -1
    mix_start_ms: int = -1
    cue_in_ms: int = 0
    intro_ms: int = 0
    mix_out_ms: int = -1
    cue_out_ms: int = -1
    hook_in_ms: int = -1
    hook_out_ms: int = -1
    hook_in: Optional[float] = None
    hook_out: Optional[float] = None
    voice_ins_ms: int = -1
    playback_level: float = 0.0
    is_normalized: bool = False
    normalization_lufs: float = 0.0
    integrated_lufs: Optional[float] = None
    silence_trimmed: bool = False
    mix_point_detected: bool = False
    bpm_detected: bool = False
    waveform_peaks: Optional[List[float]] = None
    dayparting_enabled: bool = False
    dayparting_hours: str = ""
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    disabled: bool = False
    file_type_id: Optional[str] = None
    tags: List[TrackTagSchema] = []


class MusicTrackCreate(MusicTrackBase):
    pass


class MusicTrackUpdate(BaseModel):
    artist: Optional[str] = None
    title: Optional[str] = None
    album: Optional[str] = None
    year: Optional[str] = None
    genre: Optional[str] = None
    comment: Optional[str] = None
    track_number: Optional[int] = None
    bpm: Optional[float] = None
    rating: Optional[int] = None
    category: Optional[str] = None
    weight: Optional[int] = None
    rotation_tier: Optional[str] = None
    language: Optional[str] = None
    gender: Optional[str] = None
    publisher: Optional[str] = None
    album_artist: Optional[str] = None
    composer: Optional[str] = None
    copyright_info: Optional[str] = None
    user_field_1: Optional[str] = None
    user_field_2: Optional[str] = None
    user_field_3: Optional[str] = None
    user_field_4: Optional[str] = None
    user_field_5: Optional[str] = None
    intro_start: Optional[float] = None
    intro_end: Optional[float] = None
    outro_start: Optional[float] = None
    outro_end: Optional[float] = None
    fade_in_ms: Optional[int] = None
    fade_out_ms: Optional[int] = None
    mix_point_ms: Optional[int] = None
    mix_start_ms: Optional[int] = None
    cue_in_ms: Optional[int] = None
    intro_ms: Optional[int] = None
    mix_out_ms: Optional[int] = None
    cue_out_ms: Optional[int] = None
    hook_in_ms: Optional[int] = None
    hook_out_ms: Optional[int] = None
    hook_in: Optional[float] = None
    hook_out: Optional[float] = None
    voice_ins_ms: Optional[int] = None
    playback_level: Optional[float] = None
    dayparting_enabled: Optional[bool] = None
    dayparting_hours: Optional[str] = None
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    disabled: Optional[bool] = None
    file_type_id: Optional[str] = None
    tags: Optional[List[str]] = None  # List of tag names to replace


class MusicTrackResponse(MusicTrackBase):
    id: str
    file_hash: Optional[str] = None
    date_added: datetime
    date_modified: datetime

    class Config:
        from_attributes = True


class MusicTrackListResponse(BaseModel):
    tracks: List[MusicTrackResponse]
    total: int
    page: int = 1
    page_size: int = 50


# ─── File Type ───────────────────────────────────────────────────────────

class FileTypeBase(BaseModel):
    name: str
    identifier: str = ""
    color_hex: str = "#FFFFFF"
    amp_db: float = 0.0
    fade_in_ms: int = -1
    fade_out_ms: int = -1
    mix_point_ms: int = -1
    override_previous_mix: bool = False
    treat_as_music: bool = True
    treat_as_voice: bool = False
    include_in_report: bool = True
    do_not_send_title: bool = False
    do_not_update_playcount: bool = False


class FileTypeCreate(FileTypeBase):
    pass


class FileTypeUpdate(BaseModel):
    name: Optional[str] = None
    identifier: Optional[str] = None
    color_hex: Optional[str] = None
    amp_db: Optional[float] = None
    fade_in_ms: Optional[int] = None
    fade_out_ms: Optional[int] = None
    mix_point_ms: Optional[int] = None
    override_previous_mix: Optional[bool] = None
    treat_as_music: Optional[bool] = None
    treat_as_voice: Optional[bool] = None
    include_in_report: Optional[bool] = None
    do_not_send_title: Optional[bool] = None
    do_not_update_playcount: Optional[bool] = None


class FileTypeResponse(FileTypeBase):
    id: str

    class Config:
        from_attributes = True


# ─── Scheduler ───────────────────────────────────────────────────────────

class SchedulerEventBase(BaseModel):
    name: str = ""
    group_name: str = ""
    action: str = "play"
    filename: Optional[str] = None
    command_params: str = ""
    hour: int = 0
    minute: int = 0
    second: int = 0
    days_of_week: str = "1111111"
    scheduled_at: Optional[datetime] = None
    end_date: Optional[datetime] = None
    intro_file: Optional[str] = None
    outro_file: Optional[str] = None
    repeat_interval_min: Optional[int] = None
    repeat_count: Optional[int] = None
    enabled: bool = True
    overlay: bool = False
    insert_position: str = "queue_after_current"
    run_immediately: bool = False
    pause_playlist: bool = False
    playlist_volume: Optional[float] = None
    shuffle_before_insert: bool = False
    do_not_run_if_stopped: bool = False
    expiration_date: Optional[datetime] = None
    expiration_action: str = ""
    # Tipo de disparador: "time" (basado en reloj) o "dtmf" (por tono)
    trigger_type: str = "time"
    # Secuencia DTMF esperada (solo si trigger_type == "dtmf")
    dtmf_sequence: Optional[str] = None
    # Campos legacy (mantenidos para compatibilidad)
    dtmf_enabled: bool = False
    dtmf_only: bool = False
    sort_order: int = 0


class SchedulerEventCreate(SchedulerEventBase):
    pass


class SchedulerReorderRequest(BaseModel):
    event_ids: List[str]


class SchedulerEventUpdate(BaseModel):
    name: Optional[str] = None
    group_name: Optional[str] = None
    action: Optional[str] = None
    filename: Optional[str] = None
    command_params: Optional[str] = None
    hour: Optional[int] = None
    minute: Optional[int] = None
    second: Optional[int] = None
    days_of_week: Optional[str] = None
    scheduled_at: Optional[datetime] = None
    end_date: Optional[datetime] = None
    intro_file: Optional[str] = None
    outro_file: Optional[str] = None
    repeat_interval_min: Optional[int] = None
    repeat_count: Optional[int] = None
    enabled: Optional[bool] = None
    overlay: Optional[bool] = None
    insert_position: Optional[str] = None
    run_immediately: Optional[bool] = None
    pause_playlist: Optional[bool] = None
    playlist_volume: Optional[float] = None
    shuffle_before_insert: Optional[bool] = None
    do_not_run_if_stopped: Optional[bool] = None
    expiration_date: Optional[datetime] = None
    expiration_action: Optional[str] = None
    trigger_type: Optional[str] = None
    dtmf_sequence: Optional[str] = None
    dtmf_enabled: Optional[bool] = None
    dtmf_only: Optional[bool] = None


class SchedulerEventResponse(SchedulerEventBase):
    id: str
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


# ─── Queue ───────────────────────────────────────────────────────────────

class QueueItemBase(BaseModel):
    position: int = 0
    filename: str
    artist: str = "Unknown Artist"
    title: str = "Unknown Title"
    duration: float = 0.0
    is_scheduled: bool = False
    voice_track_id: Optional[str] = None
    vt_filename: Optional[str] = None
    vt_intro_overlap: float = 0.0
    vt_outro_overlap: float = 0.0
    file_type: str = "Music"
    color_hex: str = "#FFFFFF"
    intro_ms: int = 0


class QueueItemCreate(QueueItemBase):
    pass


class QueueItemResponse(QueueItemBase):
    id: str

    class Config:
        from_attributes = True


# ─── Playlist ────────────────────────────────────────────────────────────

class PlaylistTrackBase(BaseModel):
    position: int = 0
    filename: str
    artist: str = "Unknown Artist"
    title: str = "Unknown Title"
    duration: float = 0.0
    voice_track_id: Optional[str] = None
    vt_filename: Optional[str] = None
    vt_intro_overlap: float = 0.0
    vt_outro_overlap: float = 0.0
    file_type: str = "Music"
    color_hex: str = "#FFFFFF"
    intro_ms: int = 0


class PlaylistTrackResponse(PlaylistTrackBase):
    id: str
    playlist_id: str

    class Config:
        from_attributes = True


class PlaylistBase(BaseModel):
    name: str
    description: str = ""
    is_favorite: bool = False


class PlaylistCreate(PlaylistBase):
    pass


class PlaylistUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    is_favorite: Optional[bool] = None


class PlaylistResponse(PlaylistBase):
    id: str
    created_at: datetime
    updated_at: datetime
    tracks: List[PlaylistTrackResponse] = []

    class Config:
        from_attributes = True


# ─── Playback Log ────────────────────────────────────────────────────────

class PlaybackLogCreate(BaseModel):
    track_id: Optional[str] = None
    filename: str
    title: str = "Unknown Title"
    artist: str = "Unknown Artist"
    file_type: str = "Music"
    duration: float = 0.0


class PlaybackLogUpdate(BaseModel):
    ended_at: Optional[datetime] = None
    duration_played: Optional[float] = None


class PlaybackLogResponse(BaseModel):
    id: str
    track_id: Optional[str]
    filename: str
    title: str
    artist: str
    file_type: str
    played_at: datetime
    ended_at: Optional[datetime]
    duration: float
    duration_played: Optional[float]

    class Config:
        from_attributes = True


# ─── App Settings ────────────────────────────────────────────────────────

class AppSettingResponse(BaseModel):
    key: str
    value: str
    description: str = ""
    updated_at: datetime

    class Config:
        from_attributes = True


class AppSettingUpdate(BaseModel):
    value: str
    description: Optional[str] = None


# ─── User ────────────────────────────────────────────────────────────────

class UserPermissions(BaseModel):
    manage_users: bool = False
    edit_settings: bool = False
    edit_dsp: bool = False
    manage_library: bool = False
    manage_playlists: bool = False
    manage_cartwall: bool = False
    manage_scheduler: bool = False
    playback_control: bool = False
    edit_queue: bool = False
    use_mic: bool = False
    run_now_scheduler: bool = False


class UserCreate(BaseModel):
    username: str
    password: str
    pin: str = ""
    is_admin: bool = False
    full_access: bool = False
    is_default: bool = False
    is_active: bool = True
    permissions: UserPermissions = Field(default_factory=UserPermissions)


class UserUpdate(BaseModel):
    username: Optional[str] = None
    password: Optional[str] = None
    pin: Optional[str] = None
    is_admin: Optional[bool] = None
    full_access: Optional[bool] = None
    is_default: Optional[bool] = None
    is_active: Optional[bool] = None
    permissions: Optional[UserPermissions] = None


class UserResponse(BaseModel):
    id: int
    username: str
    is_admin: bool
    full_access: bool
    is_default: bool
    is_locked: bool
    is_active: bool
    permissions: UserPermissions
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class PinLoginRequest(BaseModel):
    pin: str


class LockRequest(BaseModel):
    """Request to lock/unlock the UI."""
    pin: Optional[str] = None
    password: Optional[str] = None


class AuthStatusResponse(BaseModel):
    """Authentication status response."""
    auth_required: bool = True
    authenticated: bool = False
    user: Optional[UserResponse] = None


# ─── Voice Track ─────────────────────────────────────────────────────────

class VoiceTrackCreate(BaseModel):
    filename: str
    duration: float = 0.0
    intro_overlap: float = 0.0
    outro_overlap: float = 0.0
    assigned_artist: str = ""
    assigned_title: str = ""


class VoiceTrackUpdate(BaseModel):
    """Update schema for a voice track."""
    filename: Optional[str] = None
    duration: Optional[float] = None
    intro_overlap: Optional[float] = None
    outro_overlap: Optional[float] = None
    assigned_artist: Optional[str] = None
    assigned_title: Optional[str] = None


class VoiceTrackResponse(BaseModel):
    id: str
    filename: str
    duration: float
    intro_overlap: float
    outro_overlap: float
    created_at: datetime
    created_by: Optional[int]
    assigned_artist: str
    assigned_title: str
    playlist_track_id: Optional[str]

    class Config:
        from_attributes = True


# ─── Teaser ──────────────────────────────────────────────────────────────

class TeaserCreate(BaseModel):
    filename: str
    duration: float = 0.0
    track_count: int = 0
    tracks_json: str = "[]"


class TeaserResponse(BaseModel):
    id: str
    filename: str
    duration: float
    track_count: int
    tracks_json: str
    created_at: datetime
    created_by: Optional[int]

    class Config:
        from_attributes = True


# ─── DSP Config ──────────────────────────────────────────────────────────

class DSPConfigResponse(BaseModel):
    id: str
    config_json: str
    updated_at: datetime

    class Config:
        from_attributes = True


class DSPConfigUpdate(BaseModel):
    config_json: str


# ─── Time & Temperature TTS ──────────────────────────────────────────────

class TimeTempConfigResponse(BaseModel):
    """Response schema for Time & Temp TTS configuration."""
    id: str
    openweather_api_key: str = ""
    city_name: str = "Cobán"
    lat: float = 15.4708
    lon: float = -90.3711
    units: str = "metric"
    lang: str = "es"
    enabled: bool = True
    template: str = "It is %H%:%M% and the temperature is %T% degrees"
    template_translation: Optional[str] = "Son las %H%:%M% y la temperatura es %T% grados"
    tts_voice: str = "es_ES-carlfm-x_low"
    tts_speed: float = 1.0

    tts_noise_scale: float = 0.667
    tts_noise_w: float = 0.8
    tts_length_scale: float = 1.0
    bed_filepath: Optional[str] = None
    bed_volume: float = 0.3
    ducking_level: float = 0.2
    fade_duration_ms: int = 200
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class TimeTempConfigUpdate(BaseModel):
    """Update schema for Time & Temp TTS configuration.
    All fields are optional - only provided fields will be updated."""
    openweather_api_key: Optional[str] = None
    city_name: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    units: Optional[str] = None
    lang: Optional[str] = None
    enabled: Optional[bool] = None
    template: Optional[str] = None  # Phrase template with %H%, %M%, %T% placeholders (English)
    template_translation: Optional[str] = None  # Translation of the template (optional, falls back to template)
    tts_voice: Optional[str] = None
    tts_speed: Optional[float] = None
    tts_noise_scale: Optional[float] = None
    tts_noise_w: Optional[float] = None
    tts_length_scale: Optional[float] = None
    bed_filepath: Optional[str] = None
    bed_volume: Optional[float] = None
    ducking_level: Optional[float] = None
    fade_duration_ms: Optional[int] = None


# ─── NLP Manager ─────────────────────────────────────────────────────────

class NLPLanguageInfo(BaseModel):
    """Information about a supported NLP language."""
    code: str
    label: str
    flag: str
    model: Optional[str] = None
    installed: bool = False


class NLPModelInstallResponse(BaseModel):
    """Response from NLP model install/uninstall."""
    success: bool
    language: str
    message: str = ""



class TTSAnnouncementResponse(BaseModel):
    """Response after triggering a TTS announcement."""
    success: bool
    wav_filepath: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None
    message: str = ""


# ─── Icecast Settings ───────────────────────────────────────────

class IcecastSettings(BaseModel):
    """Icecast broadcast configuration."""
    broadcast_enabled: bool = False
    icecast_host: str = "icecast"
    icecast_port: int = 8000
    icecast_mount: str = "/live"
    icecast_password: str = "hackme"
    icecast_bitrate: int = 128
    icecast_name: str = "Cloud Radio ALOM"
    icecast_description: str = "Automated Web Radio"
    icecast_genre: str = "Various"
    icecast_url: str = "http://localhost:3000"
    icecast_public: bool = False
    icecast_format: str = "mp3"


# ─── Silence Detector ───────────────────────────────────────────

class SilenceDetectorSettings(BaseModel):
    """Silence detector configuration."""
    enabled: bool = False
    length_sec: int = 120
    threshold_db: float = -70.0
    action: str = "play_next_track"
    aux_playlist_id: Optional[str] = None
    always_load_aux_if_empty: bool = False
    shuffle_aux_before_insert: bool = False
    detect_when_paused: bool = False
    detect_when_stopped: bool = False


# ─── Library Scan ────────────────────────────────────────────────

class LibraryScanRequest(BaseModel):
    """Request to scan a directory for music files."""
    path: str = ""
    recursive: bool = True
    background: bool = False
    file_types: Optional[List[str]] = None


class LibraryScanResponse(BaseModel):
    """Response from a library scan operation."""
    task_id: str = ""
    status: str = ""
    scanned: int = 0
    added: int = 0
    updated: int = 0
    errors: int = 0
    message: str = ""


# ─── RSS Feed ────────────────────────────────────────────────────────────

class RssFeedBase(BaseModel):
    """Base schema for RSS Feed configuration."""
    name: str = ""
    url: str = ""
    target_event_id: Optional[str] = None
    enabled: bool = True
    check_interval_minutes: int = 60
    file_type: str = "Podcast"


class RssFeedCreate(RssFeedBase):
    """Schema for creating a new RSS Feed."""
    pass


class RssFeedUpdate(BaseModel):
    """Schema for updating an existing RSS Feed. All fields optional."""
    name: Optional[str] = None
    url: Optional[str] = None
    target_event_id: Optional[str] = None
    enabled: Optional[bool] = None
    check_interval_minutes: Optional[int] = None
    file_type: Optional[str] = None


class RssFeedResponse(RssFeedBase):
    """Response schema for RSS Feed, includes audit fields."""
    id: str
    last_fetched_item_guid: Optional[str] = None
    last_fetch_status: Optional[str] = None
    last_fetch_error: Optional[str] = None
    last_fetch_at: Optional[datetime] = None
    current_filepath: Optional[str] = None
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class RssFeedListResponse(BaseModel):
    """List of RSS feeds with total count."""
    feeds: List[RssFeedResponse]
    total: int


class RssFeedCheckResponse(BaseModel):
    """Response from a manual feed check."""
    feed_id: str
    feed_name: str
    status: str  # "success" | "skipped" | "error"
    message: str = ""
    new_episode: bool = False
    downloaded_file: Optional[str] = None


# ─── Generic ─────────────────────────────────────────────────────────────

class MessageResponse(BaseModel):
    message: str
    detail: Optional[str] = None


class ErrorResponse(BaseModel):
    detail: str
    error_code: Optional[str] = None
