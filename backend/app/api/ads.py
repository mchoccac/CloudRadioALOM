"""
Ad Scheduler REST API — Campaigns, Spots, Time Slots & Proof of Performance.
"""

import json
import uuid
from datetime import datetime
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.auth.deps import get_current_user, require_permission, PERM_MANAGE_SCHEDULER
from app.database import get_session
from app.models.ads import AdCampaign, AdSpot, AdScheduleSlot
from app.services.ad_scheduler import (
    build_ad_break,
    inject_ad_break,
    generate_proof_of_performance,
    proof_to_csv,
)

router = APIRouter(
    prefix="/api/ads",
    tags=["Ad Scheduler"],
    dependencies=[Depends(get_current_user)],
)


class CampaignCreate(BaseModel):
    client_name: str
    campaign_name: str
    advertiser_category: str = "General"
    start_date: Optional[datetime] = None
    end_date: Optional[datetime] = None
    max_plays: Optional[int] = None
    priority: int = 10
    enabled: bool = True


class SpotCreate(BaseModel):
    campaign_id: str
    title: str
    filepath: str
    duration: float = 30.0
    gain_db: float = 0.0
    enabled: bool = True


class SlotCreate(BaseModel):
    name: str
    hour: int
    minute: int
    days_of_week: str = "1111111"
    intro_sweeper: Optional[str] = None
    outro_sweeper: Optional[str] = None
    campaign_ids: List[str] = []
    enabled: bool = True


@router.get("/campaigns")
async def list_campaigns(session: AsyncSession = Depends(get_session)):
    res = await session.execute(
        select(AdCampaign).options(selectinload(AdCampaign.spots)).order_by(AdCampaign.created_at.desc())
    )
    campaigns = res.scalars().all()
    return {
        "campaigns": [
            {
                "id": c.id,
                "client_name": c.client_name,
                "campaign_name": c.campaign_name,
                "advertiser_category": c.advertiser_category,
                "start_date": c.start_date.isoformat() if c.start_date else None,
                "end_date": c.end_date.isoformat() if c.end_date else None,
                "max_plays": c.max_plays,
                "plays_count": c.plays_count,
                "priority": c.priority,
                "enabled": c.enabled,
                "spots": [
                    {
                        "id": s.id,
                        "title": s.title,
                        "filepath": s.filepath,
                        "duration": s.duration,
                        "gain_db": s.gain_db,
                        "enabled": s.enabled,
                    }
                    for s in c.spots
                ],
            }
            for c in campaigns
        ]
    }


@router.post("/campaigns", status_code=201)
async def create_campaign(
    payload: CampaignCreate,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    camp = AdCampaign(
        id=str(uuid.uuid4()),
        client_name=payload.client_name.strip(),
        campaign_name=payload.campaign_name.strip(),
        advertiser_category=payload.advertiser_category.strip(),
        start_date=payload.start_date,
        end_date=payload.end_date,
        max_plays=payload.max_plays,
        priority=payload.priority,
        enabled=payload.enabled,
    )
    session.add(camp)
    await session.commit()
    await session.refresh(camp)
    return {"id": camp.id, "client_name": camp.client_name, "campaign_name": camp.campaign_name}


@router.delete("/campaigns/{campaign_id}")
async def delete_campaign(
    campaign_id: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    camp = await session.get(AdCampaign, campaign_id)
    if not camp:
        raise HTTPException(status_code=404, detail="Campaign not found")
    await session.delete(camp)
    await session.commit()
    return {"status": "deleted", "id": campaign_id}


@router.post("/spots", status_code=201)
async def create_spot(
    payload: SpotCreate,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    camp = await session.get(AdCampaign, payload.campaign_id)
    if not camp:
        raise HTTPException(status_code=404, detail="Campaign not found")
    spot = AdSpot(
        id=str(uuid.uuid4()),
        campaign_id=payload.campaign_id,
        title=payload.title.strip(),
        filepath=payload.filepath.strip(),
        duration=payload.duration,
        gain_db=payload.gain_db,
        enabled=payload.enabled,
    )
    session.add(spot)
    await session.commit()
    await session.refresh(spot)
    return {"id": spot.id, "title": spot.title, "campaign_id": spot.campaign_id}


@router.delete("/spots/{spot_id}")
async def delete_spot(
    spot_id: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    spot = await session.get(AdSpot, spot_id)
    if not spot:
        raise HTTPException(status_code=404, detail="Spot not found")
    await session.delete(spot)
    await session.commit()
    return {"status": "deleted", "id": spot_id}


@router.get("/slots")
async def list_slots(session: AsyncSession = Depends(get_session)):
    res = await session.execute(select(AdScheduleSlot).order_by(AdScheduleSlot.hour, AdScheduleSlot.minute))
    slots = res.scalars().all()
    return {
        "slots": [
            {
                "id": s.id,
                "name": s.name,
                "hour": s.hour,
                "minute": s.minute,
                "days_of_week": s.days_of_week,
                "intro_sweeper": s.intro_sweeper,
                "outro_sweeper": s.outro_sweeper,
                "campaign_ids": json.loads(s.campaign_ids_json) if s.campaign_ids_json else [],
                "enabled": s.enabled,
            }
            for s in slots
        ]
    }


@router.post("/slots", status_code=201)
async def create_slot(
    payload: SlotCreate,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    slot = AdScheduleSlot(
        id=str(uuid.uuid4()),
        name=payload.name.strip(),
        hour=payload.hour,
        minute=payload.minute,
        days_of_week=payload.days_of_week,
        intro_sweeper=payload.intro_sweeper,
        outro_sweeper=payload.outro_sweeper,
        campaign_ids_json=json.dumps(payload.campaign_ids),
        enabled=payload.enabled,
    )
    session.add(slot)
    await session.commit()
    await session.refresh(slot)
    return {"id": slot.id, "name": slot.name, "hour": slot.hour, "minute": slot.minute}


@router.delete("/slots/{slot_id}")
async def delete_slot(
    slot_id: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    slot = await session.get(AdScheduleSlot, slot_id)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    await session.delete(slot)
    await session.commit()
    return {"status": "deleted", "id": slot_id}


@router.post("/slots/{slot_id}/preview-break")
async def preview_break(slot_id: str, session: AsyncSession = Depends(get_session)):
    slot = await session.get(AdScheduleSlot, slot_id)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    items = await build_ad_break(session, slot)
    return {"slot_id": slot_id, "items": items, "count": len(items)}


@router.post("/slots/{slot_id}/inject-now")
async def inject_slot_now(
    slot_id: str,
    session: AsyncSession = Depends(get_session),
    user=Depends(require_permission(PERM_MANAGE_SCHEDULER)),
):
    slot = await session.get(AdScheduleSlot, slot_id)
    if not slot:
        raise HTTPException(status_code=404, detail="Slot not found")
    count = await inject_ad_break(session, slot)
    return {"status": "injected", "slot_id": slot_id, "items_injected": count}


@router.get("/reports/proof-of-performance")
async def proof_of_performance(
    client: Optional[str] = Query(None),
    start_date: Optional[datetime] = Query(None),
    end_date: Optional[datetime] = Query(None),
    format: str = Query("json", pattern="^(json|csv|html)$"),
    session: AsyncSession = Depends(get_session),
):
    rows = await generate_proof_of_performance(session, client, start_date, end_date)
    if format == "csv":
        return Response(
            content=proof_to_csv(rows),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=proof_of_performance.csv"},
        )
    if format == "html":
        import html as _html
        tr_html = "".join(
            f"<tr><td>{_html.escape(str(r['played_at']))}</td>"
            f"<td>{_html.escape(str(r['client']))}</td>"
            f"<td>{_html.escape(str(r['spot_title']))}</td>"
            f"<td>{_html.escape(str(r['duration_played']))}s</td></tr>"
            for r in rows
        )
        doc_html = f"<html><body><h2>Proof of Performance</h2><table border='1'><tr><th>Played At</th><th>Client</th><th>Spot</th><th>Duration</th></tr>{tr_html}</table></body></html>"
        return Response(content=doc_html, media_type="text/html")
    return {"records": rows, "total": len(rows)}
