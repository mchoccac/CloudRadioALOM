"""Application configuration using pydantic-settings."""

from pydantic_settings import BaseSettings
from typing import Optional, Literal


class Settings(BaseSettings):
    """Global application settings loaded from environment variables."""

    # Audio
    audio_dir: str = "/audio"
    default_volume: float = 0.8

    # GStreamer
    gst_debug_level: int = 3  # 0=none, 1=error, 2=warn, 3=info, 4=debug

    # WebSocket
    ws_broadcast_interval_ms: int = 100  # 10Hz

    # Streaming (Icecast/Shoutcast)
    stream_host: str = "0.0.0.0"
    stream_port: int = 8000
    stream_mount: str = "/stream"
    stream_password: str = "hackme"
    stream_name: str = "Cloud Radio ALOM"
    stream_description: str = "Cloud Radio ALOM Automation"
    stream_genre: str = "Various"
    stream_url: str = "https://cloudradioalom.example.com"
    stream_bitrate: int = 128
    stream_sample_rate: int = 44100
    stream_channels: int = 2

    # Crossfade defaults (milliseconds)
    crossfade_fade_in_ms: int = 3000
    crossfade_mix_ms: int = 2500
    crossfade_fade_out_ms: int = 3000

    # Database (PostgreSQL)
    db_host: str = "db"
    db_port: int = 5432
    db_user: str = "alom"
    db_password: str = "alom_password"
    db_name: str = "cloud_radio_alom"
    db_echo: bool = False
    db_pool_size: int = 10
    db_max_overflow: int = 20

    # Redis
    redis_host: str = "redis"
    redis_port: int = 6379

    # JWT Authentication
    jwt_secret: str = "cloud-radio-alom-super-secret-key-change-in-production"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480  # 8 hours

    # Stream Archive (Grabación de Stream) — ruta fija, settings en DB
    archive_dir: str = "/archive"

    # LUFS Normalization (EBU R128)
    target_lufs: float = -16.0

    # WebRTC Ultra-Low-Latency Microphone
    webrtc_enabled: bool = True
    webrtc_stun_url: str = "stun:stun.l.google.com:19302"
    webrtc_turn_url: str = ""
    webrtc_turn_user: str = ""
    webrtc_turn_pass: str = ""
    webrtc_public_ip: str = ""
    webrtc_udp_port_range: str = "40000-40020"
    webrtc_ice_timeout_sec: int = 15

    class Config:
        env_file = ".env"
        env_file_encoding = "utf-8"


settings = Settings()
