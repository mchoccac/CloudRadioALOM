"""
Ad Scheduler Service — Commercial Break Builder with Category Clash Separation,
Sweepers, and Proof of Performance Reporting.
"""

import csv
import io
import json
import logging
from datetime import datetime
from typing import List, Dict, Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.ads import AdCampaign, AdSpot, AdScheduleSlot
from app.models.models import PlaybackLog

logger = logging.getLogger(__name__)


def _is_campaign_eligible(campaign: AdCampaign, now: datetime) -> bool:
    if not campaign.enabled:
        return False
    if campaign.start_date and campaign.start_date > now:
        return False
    if campaign.end_date and campaign.end_date < now:
        return False
    if campaign.max_plays is not None and campaign.plays_count >= campaign.max_plays:
        return False
    return True


def order_spots_avoiding_category_clash(
    candidates: List[tuple[AdCampaign, AdSpot]],
) -> List[tuple[AdCampaign, AdSpot]]:
    """
    Order spots by priority while preventing consecutive spots from the same
    advertiser_category (Category Clash) whenever alternatives exist.
    """
    remaining = sorted(
        candidates,
        key=lambda pair: (-pair[0].priority, pair[0].plays_count),
    )
    ordered: List[tuple[AdCampaign, AdSpot]] = []
    last_category: Optional[str] = None

    while remaining:
        pick_idx = None
        for idx, (camp, _spot) in enumerate(remaining):
            cat = (camp.advertiser_category or "").strip().lower()
            if last_category is None or cat != last_category:
                pick_idx = idx
                break

        if pick_idx is None:
            # All remaining spots share the same category; pick the highest priority one
            pick_idx = 0

        chosen = remaining.pop(pick_idx)
        ordered.append(chosen)
        last_category = (chosen[0].advertiser_category or "").strip().lower()

    return ordered


async def build_ad_break(
    session: AsyncSession,
    slot: AdScheduleSlot,
    now: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Build an ordered commercial break for a slot (sweepers + eligible spots)."""
    now = now or datetime.utcnow()
    target_ids: List[str] = []
    if slot.campaign_ids_json:
        try:
            parsed = json.loads(slot.campaign_ids_json)
            if isinstance(parsed, list):
                target_ids = [str(cid) for cid in parsed]
        except json.JSONDecodeError:
            target_ids = []

    query = select(AdCampaign).options(selectinload(AdCampaign.spots)).where(AdCampaign.enabled == True)
    if target_ids:
        query = query.where(AdCampaign.id.in_(target_ids))

    campaigns = (await session.execute(query)).scalars().all()
    candidates: List[tuple[AdCampaign, AdSpot]] = []
    for camp in campaigns:
        if not _is_campaign_eligible(camp, now):
            continue
        for spot in camp.spots:
            if spot.enabled:
                candidates.append((camp, spot))
                break  # One spot per campaign per break

    ordered = order_spots_avoiding_category_clash(candidates)
    items: List[Dict[str, Any]] = []

    if slot.intro_sweeper:
        items.append({"type": "sweeper_in", "filepath": slot.intro_sweeper, "title": "Ad Break Intro"})

    for camp, spot in ordered:
        items.append({
            "type": "spot",
            "campaign_id": camp.id,
            "client_name": camp.client_name,
            "advertiser_category": camp.advertiser_category,
            "spot_id": spot.id,
            "title": spot.title,
            "filepath": spot.filepath,
            "duration": spot.duration,
            "gain_db": spot.gain_db,
        })

    if slot.outro_sweeper and ordered:
        items.append({"type": "sweeper_out", "filepath": slot.outro_sweeper, "title": "Ad Break Outro"})

    return items


async def inject_ad_break(session: AsyncSession, slot: AdScheduleSlot) -> int:
    """Build and inject an ad break at the front of Redis queue."""
    from app.services.redis_queue import lpush_to_queue

    items = await build_ad_break(session, slot)
    if not items:
        return 0

    injected = 0
    for item in reversed(items):
        try:
            await lpush_to_queue({
                "filename": item["filepath"],
                "artist": item.get("client_name", "Commercial"),
                "title": item["title"],
                "duration": item.get("duration", 30.0),
                "is_scheduled": True,
            })
            injected += 1
        except Exception as e:
            logger.error(f"AdScheduler: failed to inject {item['filepath']}: {e}")

    # Increment plays_count for campaigns included in break
    for item in items:
        if item["type"] == "spot":
            camp = await session.get(AdCampaign, item["campaign_id"])
            if camp:
                camp.plays_count += 1
    await session.commit()
    return injected


async def generate_proof_of_performance(
    session: AsyncSession,
    client_name: Optional[str] = None,
    start_date: Optional[datetime] = None,
    end_date: Optional[datetime] = None,
) -> List[Dict[str, Any]]:
    """Query PlaybackLog for aired commercial spots matching client and date range."""
    query = select(PlaybackLog).where(PlaybackLog.file_type == "Commercial")
    if start_date:
        query = query.where(PlaybackLog.played_at >= start_date)
    if end_date:
        query = query.where(PlaybackLog.played_at <= end_date)
    if client_name:
        query = query.where(PlaybackLog.artist.ilike(f"%{client_name}%"))
    query = query.order_by(PlaybackLog.played_at.desc())

    logs = (await session.execute(query)).scalars().all()
    return [
        {
            "id": log.id,
            "client": log.artist,
            "spot_title": log.title,
            "filename": log.filename,
            "played_at": log.played_at.isoformat() if log.played_at else "",
            "duration_played": log.duration_played or log.duration,
        }
        for log in logs
    ]


def proof_to_csv(rows: List[Dict[str, Any]]) -> str:
    buf = io.StringIO()
    writer = csv.DictWriter(
        buf,
        fieldnames=["id", "client", "spot_title", "filename", "played_at", "duration_played"],
    )
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()
