import sys
from pathlib import Path
sys.path.append('.')
from app.engine.radio_engine import get_audio_duration
print(get_audio_duration("../audio/voice_tracks/vt_86de4cbf-4e89-43ed-bbcf-29c7047efc18.wav"))
