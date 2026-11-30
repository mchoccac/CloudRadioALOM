"""
RoyaltyLog model - Immutable playback log for royalty reporting.

Tracks every music playback event with the metadata required by
royalty collection agencies (BMI, ASCAP, SGAE, SoundExchange, etc.).

Jingles, Beds, Station IDs and other non-music file types are
excluded from royalty reports via the `file_type` field.
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import Column, String, Float, Integer, DateTime, ForeignKey, Index
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


def generate_uuid() -> str:
    return str(uuid.uuid4())


class RoyaltyLog(Base):
    """
    Immutable log entry for each music track playback.

    Designed to meet the minimum metadata requirements of:
      - SoundExchange (US digital radio)
      - BMI / ASCAP (US performance rights)
      - SGAE (Spanish / Latin American rights)
      - SOCAN / APRA / etc.
    """
    __tablename__ = "royalty_logs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    track_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)

    # Core identifiers
    filename: Mapped[str] = mapped_column(String(1024), nullable=False)
    title: Mapped[str] = mapped_column(String(512), default="Unknown Title")
    artist: Mapped[str] = mapped_column(String(512), default="Unknown Artist")
    album: Mapped[str] = mapped_column(String(512), default="")

    # ISRC (International Standard Recording Code) — optional, from metadata
    isrc: Mapped[str] = mapped_column(String(32), default="")

    # Composers / publishers (for songwriter royalties)
    composer: Mapped[str] = mapped_column(String(512), default="")
    publisher: Mapped[str] = mapped_column(String(256), default="")

    # File metadata
    file_extension: Mapped[str] = mapped_column(String(10), default="")
    file_type: Mapped[str] = mapped_column(String(64), default="Music")
    duration: Mapped[float] = mapped_column(Float, default=0.0)

    # Timing
    played_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    duration_played: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    __table_args__ = (
        Index("idx_royalty_logs_played_at", "played_at"),
        Index("idx_royalty_logs_file_type", "file_type"),
        Index("idx_royalty_logs_artist_title", "artist", "title"),
        Index("idx_royalty_logs_isrc", "isrc"),
    )
