"""
RSS Feed Management API — Cloud Radio ALOM.

Endpoints REST para gestionar feeds RSS de podcasts y noticias:
  - GET    /api/rss          → Listar todos los feeds
  - POST   /api/rss          → Crear un nuevo feed
  - PUT    /api/rss/{id}     → Actualizar un feed existente
  - DELETE /api/rss/{id}     → Eliminar un feed
  - POST   /api/rss/{id}/check-now → Forzar verificación inmediata

Dependencias:
  - FastAPI / SQLAlchemy async (inyección de sesión)
  - RssFetcher singleton (procesamiento de feeds)
"""

import ipaddress
import logging
import socket
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.models import RssFeed
from app.models.schemas import (
    RssFeedCreate,
    RssFeedUpdate,
    RssFeedResponse,
    RssFeedListResponse,
    RssFeedCheckResponse,
)
from app.services.rss_fetcher import get_rss_fetcher
from app.auth.deps import require_permission, PERM_MANAGE_SCHEDULER

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/rss",
    tags=["rss"],
    dependencies=[Depends(require_permission(PERM_MANAGE_SCHEDULER))],
)


def _validate_rss_url_safe(url: str) -> None:
    """Validate RSS URL to prevent SSRF against internal/private network targets."""
    parsed = urlparse(url)
    host = (parsed.hostname or "").strip().lower()
    if not host or host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        raise HTTPException(status_code=400, detail="URL de feed RSS no permitida (host interno)")
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise HTTPException(status_code=400, detail="URL de feed RSS no permitida (IP privada o reservada)")
    except ValueError:
        # Hostname: resolve and check if it points to internal IPs
        try:
            for info in socket.getaddrinfo(host, None):
                resolved_ip = ipaddress.ip_address(info[4][0])
                if resolved_ip.is_private or resolved_ip.is_loopback or resolved_ip.is_link_local or resolved_ip.is_reserved:
                    raise HTTPException(status_code=400, detail="URL de feed RSS apunta a una red interna")
        except socket.gaierror:
            pass


# ═════════════════════════════════════════════════════════════════════════
#  GET /api/rss — Listar todos los feeds
# ═════════════════════════════════════════════════════════════════════════

@router.get("", response_model=RssFeedListResponse)
async def list_rss_feeds(session: AsyncSession = Depends(get_session)):
    """
    Lista todos los feeds RSS configurados en la base de datos.

    Returns:
        RssFeedListResponse con la lista completa de feeds.
    """
    try:
        result = await session.execute(
            select(RssFeed).order_by(RssFeed.created_at.desc())
        )
        feeds = result.scalars().all()

        feed_responses = [
            RssFeedResponse(
                id=feed.id,
                name=feed.name,
                url=feed.url,
                target_event_id=feed.target_event_id,
                enabled=feed.enabled,
                check_interval_minutes=feed.check_interval_minutes,
                last_fetched_item_guid=feed.last_fetched_item_guid,
                last_fetch_status=feed.last_fetch_status,
                last_fetch_error=feed.last_fetch_error,
                last_fetch_at=feed.last_fetch_at,
                file_type=feed.file_type,
                current_filepath=feed.current_filepath,
                created_at=feed.created_at,
                updated_at=feed.updated_at,
            )
            for feed in feeds
        ]

        return RssFeedListResponse(
            feeds=feed_responses,
            total=len(feed_responses),
        )

    except Exception as e:
        logger.error(f"Error listing RSS feeds: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Error al listar los feeds RSS: {str(e)}",
        )


# ═════════════════════════════════════════════════════════════════════════
#  POST /api/rss — Crear un nuevo feed
# ═════════════════════════════════════════════════════════════════════════

@router.post("", response_model=RssFeedResponse, status_code=201)
async def create_rss_feed(
    feed_data: RssFeedCreate,
    session: AsyncSession = Depends(get_session),
):
    """
    Registra una nueva configuración de feed RSS.

    Valida que la URL tenga un formato mínimo aceptable y que el
    target_event_id (si se proporciona) exista en la tabla scheduler_events.

    Args:
        feed_data: Datos del feed a crear (RssFeedCreate).

    Returns:
        RssFeedResponse con los datos del feed recién creado.
    """
    # ── Validar URL ──────────────────────────────────────────────────
    url = feed_data.url.strip()
    if not url.startswith(("http://", "https://")):
        raise HTTPException(
            status_code=400,
            detail="La URL del feed debe comenzar con http:// o https://",
        )
    if len(url) < 10 or "." not in url:
        raise HTTPException(
            status_code=400,
            detail="La URL proporcionada no tiene un formato válido",
        )
    _validate_rss_url_safe(url)

    # ── Validar target_event_id si se proporciona ────────────────────
    if feed_data.target_event_id:
        from app.models.models import SchedulerEventDB

        result = await session.execute(
            select(SchedulerEventDB).where(
                SchedulerEventDB.id == str(feed_data.target_event_id)
            )
        )
        existing_event = result.scalar_one_or_none()
        if existing_event is None:
            raise HTTPException(
                status_code=400,
                detail=(
                    f"El target_event_id '{feed_data.target_event_id}' "
                    f"no corresponde a ningún evento del planificador existente"
                ),
            )

    # ── Crear el feed ────────────────────────────────────────────────
    try:
        import uuid
        from datetime import datetime

        new_feed = RssFeed(
            id=str(uuid.uuid4()),
            name=feed_data.name.strip(),
            url=url,
            target_event_id=str(feed_data.target_event_id)
                if feed_data.target_event_id
                else None,
            enabled=feed_data.enabled,
            check_interval_minutes=feed_data.check_interval_minutes,
            file_type=feed_data.file_type or "Podcast",
            last_fetched_item_guid=None,
            last_fetch_status="pending",
            last_fetch_error=None,
            last_fetch_at=None,
            current_filepath=None,
            created_at=datetime.utcnow(),
            updated_at=datetime.utcnow(),
        )

        session.add(new_feed)
        await session.flush()
        await session.refresh(new_feed)

        logger.info(
            f"Feed RSS creado: id={new_feed.id}, "
            f"name='{new_feed.name}', url='{new_feed.url}'"
        )

        return RssFeedResponse(
            id=new_feed.id,
            name=new_feed.name,
            url=new_feed.url,
            target_event_id=new_feed.target_event_id,
            enabled=new_feed.enabled,
            check_interval_minutes=new_feed.check_interval_minutes,
            last_fetched_item_guid=new_feed.last_fetched_item_guid,
            last_fetch_status=new_feed.last_fetch_status,
            last_fetch_error=new_feed.last_fetch_error,
            last_fetch_at=new_feed.last_fetch_at,
            file_type=new_feed.file_type,
            current_filepath=new_feed.current_filepath,
            created_at=new_feed.created_at,
            updated_at=new_feed.updated_at,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Error creating RSS feed: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Error al crear el feed RSS: {str(e)}",
        )


# ═════════════════════════════════════════════════════════════════════════
#  PUT /api/rss/{feed_id} — Actualizar un feed existente
# ═════════════════════════════════════════════════════════════════════════

@router.put("/{feed_id}", response_model=RssFeedResponse)
async def update_rss_feed(
    feed_id: str,
    feed_data: RssFeedUpdate,
    session: AsyncSession = Depends(get_session),
):
    """
    Actualiza los parámetros de un feed RSS existente.

    Todos los campos son opcionales (actualización parcial). Si se
    desactiva el feed (enabled=False), el worker lo ignorará en sus
    ciclos de verificación.

    Args:
        feed_id: UUID del feed a actualizar.
        feed_data: Campos a actualizar (RssFeedUpdate).

    Returns:
        RssFeedResponse con los datos actualizados.
    """
    # ── Buscar el feed ───────────────────────────────────────────────
    result = await session.execute(
        select(RssFeed).where(RssFeed.id == feed_id)
    )
    feed = result.scalar_one_or_none()

    if feed is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feed RSS con ID '{feed_id}' no encontrado",
        )

    # ── Validar URL si se actualiza ──────────────────────────────────
    if feed_data.url is not None:
        url = feed_data.url.strip()
        if not url.startswith(("http://", "https://")):
            raise HTTPException(
                status_code=400,
                detail="La URL del feed debe comenzar con http:// o https://",
            )
        feed.url = url

    # ── Validar target_event_id si se actualiza ──────────────────────
    if feed_data.target_event_id is not None:
        if feed_data.target_event_id == "":
            # Permitir desvincular el evento
            feed.target_event_id = None
        else:
            from app.models.models import SchedulerEventDB

            result_ev = await session.execute(
                select(SchedulerEventDB).where(
                    SchedulerEventDB.id == str(feed_data.target_event_id)
                )
            )
            existing_event = result_ev.scalar_one_or_none()
            if existing_event is None:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"El target_event_id '{feed_data.target_event_id}' "
                        f"no corresponde a ningún evento del planificador existente"
                    ),
                )
            feed.target_event_id = str(feed_data.target_event_id)

    # ── Actualizar campos escalares ──────────────────────────────────
    if feed_data.name is not None:
        feed.name = feed_data.name.strip()
    if feed_data.enabled is not None:
        feed.enabled = feed_data.enabled
    if feed_data.check_interval_minutes is not None:
        feed.check_interval_minutes = feed_data.check_interval_minutes
    if feed_data.file_type is not None:
        feed.file_type = feed_data.file_type

    feed.updated_at = __import__("datetime").datetime.utcnow()

    await session.flush()
    await session.refresh(feed)

    logger.info(
        f"Feed RSS actualizado: id={feed.id}, "
        f"name='{feed.name}', enabled={feed.enabled}"
    )

    return RssFeedResponse(
        id=feed.id,
        name=feed.name,
        url=feed.url,
        target_event_id=feed.target_event_id,
        enabled=feed.enabled,
        check_interval_minutes=feed.check_interval_minutes,
        last_fetched_item_guid=feed.last_fetched_item_guid,
        last_fetch_status=feed.last_fetch_status,
        last_fetch_error=feed.last_fetch_error,
        last_fetch_at=feed.last_fetch_at,
        file_type=feed.file_type,
        current_filepath=feed.current_filepath,
        created_at=feed.created_at,
        updated_at=feed.updated_at,
    )


# ═════════════════════════════════════════════════════════════════════════
#  DELETE /api/rss/{feed_id} — Eliminar un feed
# ═════════════════════════════════════════════════════════════════════════

@router.delete("/{feed_id}")
async def delete_rss_feed(
    feed_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Elimina la configuración de un feed RSS de la base de datos.

    NOTA: No elimina los archivos de audio descargados ni los tracks
    indexados en la librería. Solo remueve la configuración del feed.

    Args:
        feed_id: UUID del feed a eliminar.

    Returns:
        Mensaje de confirmación.
    """
    # ── Buscar el feed ───────────────────────────────────────────────
    result = await session.execute(
        select(RssFeed).where(RssFeed.id == feed_id)
    )
    feed = result.scalar_one_or_none()

    if feed is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feed RSS con ID '{feed_id}' no encontrado",
        )

    feed_name = feed.name

    try:
        await session.delete(feed)
        await session.flush()

        logger.info(
            f"Feed RSS eliminado: id={feed_id}, name='{feed_name}'"
        )

        return {
            "status": "ok",
            "message": f"Feed RSS '{feed_name}' eliminado correctamente",
        }

    except Exception as e:
        logger.error(f"Error deleting RSS feed {feed_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Error al eliminar el feed RSS: {str(e)}",
        )


# ═════════════════════════════════════════════════════════════════════════
#  POST /api/rss/{feed_id}/check-now — Forzar verificación inmediata
# ═════════════════════════════════════════════════════════════════════════

@router.post("/{feed_id}/check-now", response_model=RssFeedCheckResponse)
async def check_rss_feed_now(
    feed_id: str,
    session: AsyncSession = Depends(get_session),
):
    """
    Fuerza la verificación y descarga inmediata de un feed RSS.

    Este endpoint invoca de forma asíncrona a RssFetcher.process_feed_by_id()
    para descargar el episodio más reciente en ese preciso instante, sin
    esperar a que se cumpla el intervalo del cronómetro.

    Args:
        feed_id: UUID del feed a verificar.

    Returns:
        RssFeedCheckResponse con el resultado de la operación.
    """
    # ── Verificar que el feed existe ─────────────────────────────────
    result = await session.execute(
        select(RssFeed).where(RssFeed.id == feed_id)
    )
    feed = result.scalar_one_or_none()

    if feed is None:
        raise HTTPException(
            status_code=404,
            detail=f"Feed RSS con ID '{feed_id}' no encontrado",
        )

    feed_name = feed.name

    # ── Invocar al fetcher ───────────────────────────────────────────
    try:
        fetcher = get_rss_fetcher()
        check_result = await fetcher.process_feed_by_id(feed_id)

        if check_result is None:
            raise HTTPException(
                status_code=404,
                detail=f"Feed RSS con ID '{feed_id}' no encontrado durante el procesamiento",
            )

        status = check_result.get("status", "error")
        message = check_result.get("message", "Sin información disponible")
        new_episode = check_result.get("new_episode", False)
        downloaded_file = check_result.get("downloaded_file")

        logger.info(
            f"Check-now para feed '{feed_name}' (id={feed_id}): "
            f"status={status}, new_episode={new_episode}"
        )

        return RssFeedCheckResponse(
            feed_id=feed_id,
            feed_name=feed_name,
            status=status,
            message=message,
            new_episode=new_episode,
            downloaded_file=downloaded_file,
        )

    except HTTPException:
        raise
    except Exception as e:
        error_msg = str(e)
        logger.error(
            f"Error en check-now para feed '{feed_name}' (id={feed_id}): {error_msg}"
        )

        # Determinar si es un error del servidor externo o interno
        if "timeout" in error_msg.lower() or "connection" in error_msg.lower():
            raise HTTPException(
                status_code=400,
                detail=(
                    f"No se pudo conectar con el servidor del feed RSS "
                    f"'{feed_name}': {error_msg}"
                ),
            )
        elif "parse" in error_msg.lower() or "xml" in error_msg.lower():
            raise HTTPException(
                status_code=400,
                detail=(
                    f"El XML del feed RSS '{feed_name}' está corrupto "
                    f"o no es válido: {error_msg}"
                ),
            )
        else:
            raise HTTPException(
                status_code=400,
                detail=f"Error al verificar el feed RSS '{feed_name}': {error_msg}",
            )
