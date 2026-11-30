"""
Broadcast Operational Audit Logger — Persistent audit trail & CSV export.
"""

import csv
import io
from typing import List
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.models import AuditLogDB


async def record_audit(
    session: AsyncSession,
    username: str,
    action: str,
    target: str = "",
    details: str = "",
) -> AuditLogDB:
    entry = AuditLogDB(
        username=username or "system",
        action=action,
        target=target[:256],
        details=details[:2000],
    )
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return entry


def audit_logs_to_csv(rows: List[AuditLogDB]) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["created_at", "username", "action", "target", "details"])
    for r in rows:
        writer.writerow([
            r.created_at.isoformat() if r.created_at else "",
            r.username,
            r.action,
            r.target,
            r.details,
        ])
    return buf.getvalue()
