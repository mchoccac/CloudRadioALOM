"""
SQLAlchemy ORM models for Ad Scheduler (Commercial Traffic Management).
"""

from datetime import datetime
from typing import List, Optional

from sqlalchemy import String, Float, Integer, Boolean, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship, Mapped, mapped_column

from app.database import Base
from app.models.models import generate_uuid


class AdCampaign(Base):
    """Commercial advertising campaign with date range, play cap, and Category Clash."""
    __tablename__ = "ad_campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    client_name: Mapped[str] = mapped_column(String(256), nullable=False, index=True)
    campaign_name: Mapped[str] = mapped_column(String(256), nullable=False)
    advertiser_category: Mapped[str] = mapped_column(String(128), default="General", index=True)
    start_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    end_date: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    max_plays: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    plays_count: Mapped[int] = mapped_column(Integer, default=0)
    priority: Mapped[int] = mapped_column(Integer, default=10)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    spots: Mapped[List["AdSpot"]] = relationship(
        "AdSpot", back_populates="campaign", cascade="all, delete-orphan"
    )


class AdSpot(Base):
    """Individual commercial audio spot belonging to an AdCampaign."""
    __tablename__ = "ad_spots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    campaign_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ad_campaigns.id", ondelete="CASCADE"), nullable=False, index=True
    )
    title: Mapped[str] = mapped_column(String(256), nullable=False)
    filepath: Mapped[str] = mapped_column(String(1024), nullable=False)
    duration: Mapped[float] = mapped_column(Float, default=30.0)
    gain_db: Mapped[float] = mapped_column(Float, default=0.0)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    campaign: Mapped["AdCampaign"] = relationship("AdCampaign", back_populates="spots")


class AdScheduleSlot(Base):
    """Commercial break time slot (Hour x Minute) with optional intro/outro sweepers."""
    __tablename__ = "ad_schedule_slots"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=generate_uuid)
    station_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("stations.id", ondelete="CASCADE"), default=1, nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False)
    hour: Mapped[int] = mapped_column(Integer, default=0)
    minute: Mapped[int] = mapped_column(Integer, default=0)
    days_of_week: Mapped[str] = mapped_column(String(7), default="1111111")
    intro_sweeper: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    outro_sweeper: Mapped[Optional[str]] = mapped_column(String(1024), nullable=True)
    campaign_ids_json: Mapped[str] = mapped_column(Text, default="[]")
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
