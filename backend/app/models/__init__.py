"""Data models and schemas."""

# Import all models so SQLAlchemy's metadata.create_all() picks them up
from app.models.models import (
    StationDB,
    UserStationDB,
    MusicTrack,
    TrackTag,
    FileType,
    SchedulerEventDB,
    CartWallConfig,
    PlaylistHistory,
    QueueItemDB,
    PlaylistDB,
    PlaylistTrackDB,
    PlaybackLog,
    AppSetting,
    User,
    VoiceTrackDB,
    TeaserDB,
    DSPConfigDB,
    TimeTempConfig,
)
from app.models.royalty_log import RoyaltyLog
from app.models.ads import AdCampaign, AdSpot, AdScheduleSlot
