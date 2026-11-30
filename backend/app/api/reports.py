"""
Reports API Router - Generates playback history reports in CSV, HTML, and TXT formats.
Also includes Royalty Logging endpoints for BMI/ASCAP/SGAE/SoundExchange compliance.

Endpoints:
    GET /api/reports/generate      - Generate a report with filters
    GET /api/reports/stats          - Get summary statistics
    GET /api/reports/royalty        - Paginated royalty log history with date filters
    GET /api/reports/royalty/export - Export royalty logs as CSV or XML
"""

import csv
import io
import xml.etree.ElementTree as ET
import logging
from datetime import datetime, date, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from sqlalchemy import select, func, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_session
from app.models.models import PlaybackLog
from app.models.royalty_log import RoyaltyLog
from app.auth.deps import get_current_user

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/api/reports",
    tags=["reports"],
    dependencies=[Depends(get_current_user)],
)


@router.get("/generate")
async def generate_report(
    start_date: str = Query(..., description="Start date (ISO format: YYYY-MM-DD)"),
    end_date: str = Query(..., description="End date (ISO format: YYYY-MM-DD)"),
    file_type: Optional[str] = Query(None, description="Filter by file type (Music, Commercial, Jingle, etc.)"),
    search_query: Optional[str] = Query(None, description="Search in title or artist"),
    format: str = Query("csv", description="Output format: csv, html, txt"),
    session: AsyncSession = Depends(get_session),
):
    """
    Generate a playback history report.

    Returns a downloadable file (CSV, HTML, or TXT) with the filtered results.
    """
    # Validate dates
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")

    if start > end:
        raise HTTPException(status_code=400, detail="start_date must be before end_date.")

    if format not in ("csv", "html", "txt"):
        raise HTTPException(status_code=400, detail="Invalid format. Use csv, html, or txt.")

    # Build query
    query = select(PlaybackLog).where(
        and_(
            PlaybackLog.played_at >= start,
            PlaybackLog.played_at <= end,
        )
    ).order_by(PlaybackLog.played_at.asc())

    if file_type:
        query = query.where(PlaybackLog.file_type == file_type)

    if search_query:
        search_pattern = f"%{search_query}%"
        query = query.where(
            PlaybackLog.title.ilike(search_pattern) | PlaybackLog.artist.ilike(search_pattern)
        )

    # Execute query
    result = await session.execute(query)
    logs = result.scalars().all()

    # Generate content based on format
    if format == "csv":
        content, media_type, filename = _generate_csv(logs, start_date, end_date)
    elif format == "html":
        content, media_type, filename = _generate_html(logs, start_date, end_date)
    else:  # txt
        content, media_type, filename = _generate_txt(logs, start_date, end_date)

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": media_type,
        },
    )


@router.get("/stats")
async def get_report_stats(
    start_date: str = Query(..., description="Start date (ISO format: YYYY-MM-DD)"),
    end_date: str = Query(..., description="End date (ISO format: YYYY-MM-DD)"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get summary statistics for a date range.
    """
    try:
        start = datetime.strptime(start_date, "%Y-%m-%d").replace(tzinfo=timezone.utc)
        end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid date format. Use YYYY-MM-DD.")

    # Total tracks played
    total_query = select(func.count(PlaybackLog.id)).where(
        and_(PlaybackLog.played_at >= start, PlaybackLog.played_at <= end)
    )
    total_result = await session.execute(total_query)
    total_tracks = total_result.scalar() or 0

    # Total play time (sum of duration_played)
    time_query = select(func.sum(PlaybackLog.duration_played)).where(
        and_(PlaybackLog.played_at >= start, PlaybackLog.played_at <= end)
    )
    time_result = await session.execute(time_query)
    total_seconds = time_result.scalar() or 0.0

    # Breakdown by file_type
    type_query = select(
        PlaybackLog.file_type,
        func.count(PlaybackLog.id).label("count"),
        func.sum(PlaybackLog.duration_played).label("total_seconds"),
    ).where(
        and_(PlaybackLog.played_at >= start, PlaybackLog.played_at <= end)
    ).group_by(PlaybackLog.file_type)

    type_result = await session.execute(type_query)
    breakdown = []
    for row in type_result:
        breakdown.append({
            "file_type": row.file_type,
            "count": row.count,
            "total_seconds": float(row.total_seconds or 0),
        })

    return {
        "start_date": start_date,
        "end_date": end_date,
        "total_tracks": total_tracks,
        "total_play_time_seconds": total_seconds,
        "total_play_time_formatted": _format_duration(total_seconds),
        "breakdown": breakdown,
    }


def _generate_csv(logs, start_date: str, end_date: str) -> tuple:
    """Generate CSV report content."""
    output = io.StringIO()
    writer = csv.writer(output)

    # Header
    writer.writerow(["ID", "Track ID", "Filename", "Title", "Artist", "File Type", "Start", "End", "Played (s)", "Duration (s)"])

    # Data rows
    for log in logs:
        writer.writerow([
            log.id,
            log.track_id or "",
            log.filename,
            log.title,
            log.artist,
            log.file_type,
            log.played_at.isoformat() if log.played_at else "",
            log.ended_at.isoformat() if log.ended_at else "",
            f"{log.duration_played:.2f}" if log.duration_played is not None else "",
            f"{log.duration:.2f}",
        ])

    content = output.getvalue()
    output.close()

    filename = f"radio_report_{start_date}_to_{end_date}.csv"
    return content, "text/csv; charset=utf-8", filename


def _generate_html(logs, start_date: str, end_date: str) -> tuple:
    """Generate HTML report content."""
    rows_html = ""
    for log in logs:
        rows_html += f"""<tr>
            <td>{_escape_html(log.title)}</td>
            <td>{_escape_html(log.artist)}</td>
            <td>{_escape_html(log.file_type)}</td>
            <td>{log.played_at.strftime('%Y-%m-%d %H:%M:%S') if log.played_at else ''}</td>
            <td>{log.ended_at.strftime('%Y-%m-%d %H:%M:%S') if log.ended_at else ''}</td>
            <td>{f"{log.duration_played:.2f}" if log.duration_played is not None else ''}</td>
            <td>{log.duration:.2f}</td>
        </tr>
"""

    content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>Cloud Radio ALOM - Playback Report</title>
    <style>
        body {{ font-family: Arial, sans-serif; margin: 20px; }}
        h1 {{ color: #1a56db; }}
        .summary {{ margin: 10px 0; padding: 10px; background: #f3f4f6; border-radius: 5px; }}
        table {{ width: 100%; border-collapse: collapse; margin-top: 15px; }}
        th {{ background: #1a56db; color: white; padding: 8px; text-align: left; }}
        td {{ padding: 6px 8px; border-bottom: 1px solid #e5e7eb; }}
        tr:nth-child(even) {{ background: #f9fafb; }}
        .footer {{ margin-top: 20px; font-size: 0.8em; color: #6b7280; }}
    </style>
</head>
<body>
    <h1>Cloud Radio ALOM</h1>
    <h2>Playback Report</h2>
    <div class="summary">
        <strong>Period:</strong> {_escape_html(start_date)} to {_escape_html(end_date)}<br>
        <strong>Total tracks:</strong> {len(logs)}
    </div>
    <table>
        <thead>
            <tr>
                <th>Title</th>
                <th>Artist</th>
                <th>Type</th>
                <th>Start time</th>
                <th>End time</th>
                <th>Played (s)</th>
                <th>Duration (s)</th>
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>
    <div class="footer">
        Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} by Cloud Radio ALOM
    </div>
</body>
</html>"""

    filename = f"radio_report_{start_date}_to_{end_date}.html"
    return content, "text/html; charset=utf-8", filename


def _generate_txt(logs, start_date: str, end_date: str) -> tuple:
    """Generate plain text report content."""
    lines = []
    lines.append("=" * 80)
    lines.append("CLOUD RADIO ALOM - PLAYBACK REPORT")
    lines.append("=" * 80)
    lines.append(f"Period: {start_date} to {end_date}")
    lines.append(f"Total tracks: {len(logs)}")
    lines.append("-" * 80)
    lines.append("")

    for i, log in enumerate(logs, 1):
        lines.append(f"#{i}")
        lines.append(f"  Title:    {log.title}")
        lines.append(f"  Artist:   {log.artist}")
        lines.append(f"  Type:     {log.file_type}")
        lines.append(f"  File:     {log.filename}")
        lines.append(f"  Start:    {log.played_at.strftime('%Y-%m-%d %H:%M:%S') if log.played_at else ''}")
        lines.append(f"  End:      {log.ended_at.strftime('%Y-%m-%d %H:%M:%S') if log.ended_at else ''}")
        if log.duration_played is not None:
            lines.append(f"  Played:   {log.duration_played:.2f}s")
        lines.append(f"  Duration: {log.duration:.2f}s")
    lines.append("=" * 80)
    lines.append(f"Generated on {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    lines.append("=" * 80)

    content = "\n".join(lines)
    filename = f"radio_report_{start_date}_to_{end_date}.txt"
    return content, "text/plain; charset=utf-8", filename


def _escape_html(text: str) -> str:
    """Escape HTML special characters."""
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _format_duration(seconds: float) -> str:
    """Format seconds to human-readable duration."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hours > 0:
        return f"{hours}h {minutes}m {secs}s"
    elif minutes > 0:
        return f"{minutes}m {secs}s"
    else:
        return f"{secs}s"


# ═══════════════════════════════════════════════════════════════════
# ROYALTY LOGGING ENDPOINTS (BMI/ASCAP/SGAE/SoundExchange)
# ═══════════════════════════════════════════════════════════════════


@router.get("/royalty")
async def get_royalty_logs(
    start_date: Optional[str] = Query(None, description="Start date (ISO format: YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (ISO format: YYYY-MM-DD)"),
    artist: Optional[str] = Query(None, description="Filter by artist"),
    isrc: Optional[str] = Query(None, description="Filter by ISRC code"),
    page: int = Query(1, ge=1, description="Page number"),
    page_size: int = Query(50, ge=1, le=500, description="Items per page"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get paginated royalty log history with optional date/artist/ISRC filters.
    Only returns Music-type tracks (excludes Jingles, Beds, Commercials).
    """
    # Build base query
    base_query = select(RoyaltyLog).where(
        RoyaltyLog.file_type == "Music"
    )

    # Apply date filters
    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d")
            base_query = base_query.where(RoyaltyLog.played_at >= start)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format. Use YYYY-MM-DD.")

    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59)
            base_query = base_query.where(RoyaltyLog.played_at <= end)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format. Use YYYY-MM-DD.")

    # Apply other filters
    if artist:
        base_query = base_query.where(RoyaltyLog.artist.ilike(f"%{artist}%"))
    if isrc:
        base_query = base_query.where(RoyaltyLog.isrc == isrc)

    # Count total
    count_query = select(func.count()).select_from(base_query.subquery())
    count_result = await session.execute(count_query)
    total = count_result.scalar() or 0

    # Get paginated results
    query = base_query.order_by(desc(RoyaltyLog.played_at))
    query = query.offset((page - 1) * page_size).limit(page_size)
    result = await session.execute(query)
    logs = result.scalars().all()

    # Build response
    items = []
    for log in logs:
        items.append({
            "id": log.id,
            "track_id": log.track_id,
            "filename": log.filename,
            "title": log.title,
            "artist": log.artist,
            "album": log.album,
            "isrc": log.isrc or "",
            "composer": log.composer or "",
            "publisher": log.publisher or "",
            "file_extension": log.file_extension,
            "file_type": log.file_type,
            "duration": log.duration,
            "duration_played": log.duration_played,
            "played_at": log.played_at.isoformat() if log.played_at else None,
        })

    return {
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": max(1, (total + page_size - 1) // page_size),
    }


@router.get("/royalty/export")
async def export_royalty_logs(
    start_date: Optional[str] = Query(None, description="Start date (ISO format: YYYY-MM-DD)"),
    end_date: Optional[str] = Query(None, description="End date (ISO format: YYYY-MM-DD)"),
    format: str = Query("csv", description="Export format: csv or xml"),
    session: AsyncSession = Depends(get_session),
):
    """
    Export royalty logs as CSV or XML for submission to BMI, ASCAP, SGAE, or SoundExchange.
    Only includes Music-type tracks (excludes Jingles, Beds, Commercials).
    """
    if format not in ("csv", "xml"):
        raise HTTPException(status_code=400, detail="Invalid format. Use csv or xml.")

    # Build query
    query = select(RoyaltyLog).where(
        RoyaltyLog.file_type == "Music"
    ).order_by(RoyaltyLog.played_at.asc())

    if start_date:
        try:
            start = datetime.strptime(start_date, "%Y-%m-%d")
            query = query.where(RoyaltyLog.played_at >= start)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid start_date format. Use YYYY-MM-DD.")

    if end_date:
        try:
            end = datetime.strptime(end_date, "%Y-%m-%d").replace(hour=23, minute=59, second=59, microsecond=999999)
            query = query.where(RoyaltyLog.played_at <= end)
        except ValueError:
            raise HTTPException(status_code=400, detail="Invalid end_date format. Use YYYY-MM-DD.")

    result = await session.execute(query)
    logs = result.scalars().all()

    if format == "csv":
        content, media_type, filename = _generate_royalty_csv(logs, start_date or "all", end_date or "all")
    else:
        content, media_type, filename = _generate_royalty_xml(logs, start_date or "all", end_date or "all")

    return Response(
        content=content,
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{filename}"',
            "Content-Type": media_type,
        },
    )


def _generate_royalty_csv(logs, start_date: str, end_date: str) -> tuple:
    """
    Generate CSV in a format compatible with BMI/ASCAP/SGAE/SoundExchange requirements.
    Fields: Timestamp, Artist, Title, Album, ISRC, Composer, Publisher, Duration, File Type
    """
    output = io.StringIO()
    writer = csv.writer(output)

    # Header row (standardized for royalty reporting)
    writer.writerow([
        "Timestamp",
        "Artist",
        "Title",
        "Album",
        "ISRC",
        "Composer",
        "Publisher",
        "Duration (s)",
        "Duration Played (s)",
        "File Extension",
        "File Type",
    ])

    for log in logs:
        writer.writerow([
            log.played_at.strftime("%Y-%m-%d %H:%M:%S UTC") if log.played_at else "",
            log.artist,
            log.title,
            log.album or "",
            log.isrc or "",
            log.composer or "",
            log.publisher or "",
            f"{log.duration:.2f}",
            f"{log.duration_played:.2f}" if log.duration_played is not None else "",
            log.file_extension or "",
            log.file_type,
        ])

    content = output.getvalue()
    output.close()

    period = f"{start_date}_to_{end_date}" if start_date != "all" else "all"
    filename = f"royalty_report_{period}.csv"
    return content, "text/csv; charset=utf-8", filename


def _generate_royalty_xml(logs, start_date: str, end_date: str) -> tuple:
    """
    Generate XML in a format compatible with SoundExchange and other PROs.
    Structure:
    <RoyaltyReport>
        <Header>...</Header>
        <Playbacks>
            <Playback>...</Playback>
        </Playbacks>
    </RoyaltyReport>
    """
    # Create root element
    root = ET.Element("RoyaltyReport")
    root.set("xmlns", "http://cloudradioalom.com/royalty")
    root.set("generated", datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    root.set("period_start", start_date)
    root.set("period_end", end_date)

    # Header
    header = ET.SubElement(root, "Header")
    ET.SubElement(header, "Generator").text = "Cloud Radio ALOM"
    ET.SubElement(header, "Version").text = "1.0"
    ET.SubElement(header, "Format").text = "Royalty Log Export"
    ET.SubElement(header, "TotalTracks").text = str(len(logs))

    # Playbacks
    playbacks = ET.SubElement(root, "Playbacks")

    for log in logs:
        pb = ET.SubElement(playbacks, "Playback")

        ET.SubElement(pb, "Timestamp").text = (
            log.played_at.strftime("%Y-%m-%dT%H:%M:%SZ") if log.played_at else ""
        )
        ET.SubElement(pb, "Artist").text = log.artist or ""
        ET.SubElement(pb, "Title").text = log.title or ""
        ET.SubElement(pb, "Album").text = log.album or ""
        ET.SubElement(pb, "ISRC").text = log.isrc or ""
        ET.SubElement(pb, "Composer").text = log.composer or ""
        ET.SubElement(pb, "Publisher").text = log.publisher or ""
        ET.SubElement(pb, "Duration").text = f"{log.duration:.2f}"
        if log.duration_played is not None:
            ET.SubElement(pb, "DurationPlayed").text = f"{log.duration_played:.2f}"
        ET.SubElement(pb, "FileExtension").text = log.file_extension or ""
        ET.SubElement(pb, "FileType").text = log.file_type or ""

    # Serialize to string
    tree = ET.ElementTree(root)
    output = io.BytesIO()
    tree.write(output, encoding="utf-8", xml_declaration=True)
    content = output.getvalue()
    output.close()

    period = f"{start_date}_to_{end_date}" if start_date != "all" else "all"
    filename = f"royalty_report_{period}.xml"
    return content, "application/xml; charset=utf-8", filename


@router.get("/audience")
async def get_audience_telemetry(
    limit: int = Query(50, ge=1, le=500),
    session: AsyncSession = Depends(get_session),
):
    """Get Icecast listener telemetry snapshots and summary stats."""
    from app.models.models import ListenerSnapshot
    res = await session.execute(
        select(ListenerSnapshot)
        .order_by(ListenerSnapshot.recorded_at.desc())
        .limit(limit)
    )
    rows = res.scalars().all()
    listeners_list = [r.listeners for r in rows]
    peak = max([r.peak_listeners for r in rows], default=0)
    avg = round(sum(listeners_list) / len(listeners_list), 1) if listeners_list else 0.0
    latest = rows[0].listeners if rows else 0
    return {
        "latest_listeners": latest,
        "peak_listeners": peak,
        "avg_listeners": avg,
        "snapshots": [
            {
                "id": r.id,
                "recorded_at": r.recorded_at.isoformat() if r.recorded_at else None,
                "listeners": r.listeners,
                "peak_listeners": r.peak_listeners,
                "mount": r.mount,
                "current_track": r.current_track,
            }
            for r in rows
        ],
    }
