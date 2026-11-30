"""
REST API endpoints for Cart Wall management.

Provides CRUD operations for cart wall configurations
and playback of cart wall items.
"""

import json
import logging
from typing import List, Optional, Dict, Any
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from app.database import get_session
from app.models.models import CartWallConfig
from app.engine.radio_engine import get_engine
from app.auth.deps import get_current_user, require_permission, PERM_MANAGE_CARTWALL, PERM_PLAYBACK_CONTROL

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/cartwall",
    tags=["Cart Wall"],
    dependencies=[Depends(get_current_user)],
)


# ─── Schemas ────────────────────────────────────────────────────────────

class CartCell(BaseModel):
    """A single cell in the cart wall grid."""
    id: str
    name: str = ""
    filename: str = ""
    color: str = "#3b82f6"
    key: str = ""  # Keyboard shortcut (e.g., "F1", "1", "A")


class CartWallCreate(BaseModel):
    """Create a new cart wall configuration."""
    name: str = "Cart Wall"
    rows: int = 4
    columns: int = 4
    cells: List[CartCell] = []


class CartWallUpdate(BaseModel):
    """Update an existing cart wall configuration."""
    name: Optional[str] = None
    rows: Optional[int] = None
    columns: Optional[int] = None
    cells: Optional[List[CartCell]] = None


class CartWallResponse(BaseModel):
    """Cart wall configuration response."""
    id: str
    name: str
    rows: int
    columns: int
    cells: List[CartCell]
    created_at: str
    updated_at: str


# ─── Helpers ────────────────────────────────────────────────────────────

def _parse_cells(cells_json: str) -> List[CartCell]:
    """Parse cells JSON string to list of CartCell."""
    try:
        data = json.loads(cells_json)
        return [CartCell(**cell) for cell in data]
    except (json.JSONDecodeError, Exception) as e:
        logger.warning(f"Failed to parse cells: {e}")
        return []


def _serialize_cells(cells: List[CartCell]) -> str:
    """Serialize list of CartCell to JSON string."""
    items = []
    for cell in cells:
        if isinstance(cell, CartCell):
            items.append(cell.model_dump())
        elif isinstance(cell, dict):
            items.append(cell)
        else:
            items.append(cell)
    return json.dumps(items)


def _to_response(config: CartWallConfig) -> CartWallResponse:
    """Convert ORM model to response schema."""
    return CartWallResponse(
        id=config.id,
        name=config.name,
        rows=config.rows,
        columns=config.columns,
        cells=_parse_cells(config.cells),
        created_at=config.created_at.isoformat() if config.created_at else "",
        updated_at=config.updated_at.isoformat() if config.updated_at else "",
    )


# ─── Endpoints ──────────────────────────────────────────────────────────

@router.get("/configs", response_model=List[CartWallResponse])
async def list_configs(db: AsyncSession = Depends(get_session)):
    """List all cart wall configurations."""
    result = await db.execute(select(CartWallConfig).order_by(CartWallConfig.updated_at.desc()))
    configs = result.scalars().all()
    return [_to_response(c) for c in configs]


@router.get("/configs/{config_id}", response_model=CartWallResponse)
async def get_config(config_id: str, db: AsyncSession = Depends(get_session)):
    """Get a specific cart wall configuration."""
    result = await db.execute(select(CartWallConfig).where(CartWallConfig.id == config_id))
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="Cart wall config not found")
    return _to_response(config)


@router.post("/configs", response_model=CartWallResponse, status_code=201, dependencies=[Depends(require_permission(PERM_MANAGE_CARTWALL))])
async def create_config(
    create: CartWallCreate,
    db: AsyncSession = Depends(get_session),
):
    """Create a new cart wall configuration."""
    config = CartWallConfig(
        name=create.name,
        rows=create.rows,
        columns=create.columns,
        cells=_serialize_cells(create.cells),
    )
    db.add(config)
    await db.commit()
    await db.refresh(config)
    logger.info(f"Created cart wall config: {config.name} ({config.id})")
    return _to_response(config)


@router.put("/configs/{config_id}", response_model=CartWallResponse, dependencies=[Depends(require_permission(PERM_MANAGE_CARTWALL))])
async def update_config(
    config_id: str,
    update: CartWallUpdate,
    db: AsyncSession = Depends(get_session),
):
    """Update a cart wall configuration."""
    result = await db.execute(select(CartWallConfig).where(CartWallConfig.id == config_id))
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="Cart wall config not found")

    update_data = update.model_dump(exclude_unset=True)
    if "cells" in update_data and update_data["cells"] is not None:
        update_data["cells"] = _serialize_cells(update_data["cells"])

    for key, value in update_data.items():
        setattr(config, key, value)

    config.updated_at = datetime.utcnow()
    await db.commit()
    await db.refresh(config)
    logger.info(f"Updated cart wall config: {config.name}")
    return _to_response(config)


@router.delete("/configs/{config_id}", status_code=204, dependencies=[Depends(require_permission(PERM_MANAGE_CARTWALL))])
async def delete_config(config_id: str, db: AsyncSession = Depends(get_session)):
    """Delete a cart wall configuration."""
    result = await db.execute(select(CartWallConfig).where(CartWallConfig.id == config_id))
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="Cart wall config not found")
    await db.delete(config)
    await db.commit()
    logger.info(f"Deleted cart wall config: {config.id}")


@router.post("/play/{cell_id}", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def play_cart_cell(cell_id: str, db: AsyncSession = Depends(get_session)):
    """
    Play the audio assigned to a specific cart wall cell.
    Uses the first available cart wall config.
    """
    # Get the most recently updated config
    result = await db.execute(
        select(CartWallConfig).order_by(CartWallConfig.updated_at.desc()).limit(1)
    )
    config = result.scalar_one_or_none()
    if not config:
        raise HTTPException(status_code=404, detail="No cart wall config found")

    cells = _parse_cells(config.cells)
    cell = next((c for c in cells if c.id == cell_id), None)
    if not cell:
        raise HTTPException(status_code=404, detail=f"Cell {cell_id} not found")

    if not cell.filename:
        raise HTTPException(status_code=400, detail=f"Cell {cell_id} has no audio file assigned")

    engine = get_engine()
    success = engine.play_cart(cell.filename)
    if not success:
        raise HTTPException(status_code=500, detail=f"Failed to play {cell.filename}")

    return {"status": "ok", "cell_id": cell_id, "filename": cell.filename, "name": cell.name}


@router.post("/stop", dependencies=[Depends(require_permission(PERM_PLAYBACK_CONTROL))])
async def stop_all_carts():
    """Stop all currently playing cart/jingle items."""
    engine = get_engine()
    engine.stop_all_carts()
    return {"status": "ok", "action": "stop_all_carts"}
