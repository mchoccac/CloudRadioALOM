import asyncio
from app.database import init_db, close_db, get_session_sync
from app.services.library_scanner import LibraryScanner
from app.config import settings
from pathlib import Path

async def main():
    await init_db()
    SessionMaker = get_session_sync()
    async with SessionMaker() as session:
        scanner = LibraryScanner(session)
        audio_dir = Path(settings.audio_dir)
        print(f"Scanning {audio_dir} for waveforms...")
        for f in audio_dir.iterdir():
            if f.is_file() and f.suffix.lower() in {'.mp3', '.wav', '.flac', '.m4a'}:
                print(f"Scanning {f.name}...")
                await scanner._process_file(f)
        await session.commit()
    await close_db()
    print("Done")

if __name__ == '__main__':
    asyncio.run(main())
