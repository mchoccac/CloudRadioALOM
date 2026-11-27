"""
Migration script: Add playlist_track_id column to voice_tracks table
and backfill existing VTs with FK data.

Run: docker compose exec -T backend python3 migrate_vt_playlist_track.py
"""

import asyncio
import logging

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("migrate_vt_playlist_track")

async def migrate():
    from app.database import get_session
    from app.models.models import VoiceTrackDB, PlaylistTrackDB
    from sqlalchemy import select, text

    async for session in get_session():
        # 1. Add column if it doesn't exist (safe to run multiple times)
        try:
            await session.execute(text(
                "ALTER TABLE voice_tracks ADD COLUMN IF NOT EXISTS playlist_track_id VARCHAR(36) REFERENCES playlist_tracks(id) ON DELETE SET NULL"
            ))
            await session.execute(text(
                "CREATE INDEX IF NOT EXISTS idx_voice_tracks_playlist_track_id ON voice_tracks(playlist_track_id)"
            ))
            await session.commit()
            logger.info("Column playlist_track_id added to voice_tracks")
        except Exception as e:
            logger.warning(f"Column may already exist: {e}")
            await session.rollback()

        # 2. Backfill existing VTs: match by assigned_artist + assigned_title
        result = await session.execute(
            select(VoiceTrackDB).where(
                VoiceTrackDB.playlist_track_id.is_(None),
                VoiceTrackDB.assigned_artist != "",
                VoiceTrackDB.assigned_title != "",
            )
        )
        vts = result.scalars().all()
        logger.info(f"Found {len(vts)} VTs to backfill")

        backfilled = 0
        for vt in vts:
            # Find matching playlist_track by artist+title (sin filtrar por voice_track_id,
            # porque los VTs legacy pueden no tener el FK en playlist_tracks)
            pt_result = await session.execute(
                select(PlaylistTrackDB).where(
                    PlaylistTrackDB.artist == vt.assigned_artist,
                    PlaylistTrackDB.title == vt.assigned_title,
                ).limit(1)
            )
            pt = pt_result.scalar_one_or_none()
            if pt:
                vt.playlist_track_id = pt.id
                pt.voice_track_id = vt.id
                pt.vt_filename = vt.filename
                pt.vt_intro_overlap = vt.intro_overlap
                pt.vt_outro_overlap = vt.outro_overlap
                backfilled += 1
                logger.info(f"  VT {vt.id[:8]} → playlist_track {pt.id[:8]} ({vt.assigned_artist} - {vt.assigned_title})")

        await session.commit()
        logger.info(f"Backfilled {backfilled} VTs with playlist_track_id")

        # 3. Verify
        result2 = await session.execute(
            select(VoiceTrackDB).where(VoiceTrackDB.playlist_track_id.isnot(None))
        )
        total = len(result2.scalars().all())
        logger.info(f"Total VTs with playlist_track_id: {total}")

        break  # Only one session

if __name__ == "__main__":
    asyncio.run(migrate())
