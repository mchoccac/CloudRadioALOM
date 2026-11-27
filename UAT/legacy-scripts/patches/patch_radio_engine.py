import re

with open("app/engine/radio_engine.py", "r") as f:
    content = f.read()

# Add save/load methods to RadioEngine class
save_load_methods = """
    def save_local_queue(self):
        \"\"\"Save the local in-memory queue and current index to Redis.\"\"\"
        if not self.redis_sync: return
        try:
            import json
            data = {
                "current_index": self._current_index,
                "queue": [
                    {
                        "id": getattr(track, 'id', ""),
                        "filename": getattr(track, 'filename', ""),
                        "artist": getattr(track, 'artist', "Unknown"),
                        "title": getattr(track, 'title', "Unknown"),
                        "duration": getattr(track, 'duration', 0.0),
                        "is_scheduled": getattr(track, 'is_scheduled', False),
                        "voice_track_id": getattr(track, 'voice_track_id', None),
                        "vt_filename": getattr(track, 'vt_filename', None),
                        "vt_intro_overlap": getattr(track, 'vt_intro_overlap', 0.0),
                        "vt_outro_overlap": getattr(track, 'vt_outro_overlap', 0.0)
                    } for track in self._queue
                ]
            }
            self.redis_sync.set("radio_local_queue", json.dumps(data))
        except Exception as e:
            logger.error(f"Error saving local queue to Redis: {e}")

    def load_local_queue(self):
        \"\"\"Load the local in-memory queue and current index from Redis.\"\"\"
        if not self.redis_sync: return
        try:
            import json
            data_str = self.redis_sync.get("radio_local_queue")
            if data_str:
                data = json.loads(data_str)
                with self._lock:
                    self._queue.clear()
                    for t in data.get("queue", []):
                        self._queue.append(TrackData(
                            id=t.get("id", ""),
                            filename=t.get("filename", ""),
                            artist=t.get("artist", "Unknown"),
                            title=t.get("title", "Unknown"),
                            duration=t.get("duration", 0.0),
                            is_scheduled=t.get("is_scheduled", False),
                            voice_track_id=t.get("voice_track_id"),
                            vt_filename=t.get("vt_filename"),
                            vt_intro_overlap=t.get("vt_intro_overlap", 0.0),
                            vt_outro_overlap=t.get("vt_outro_overlap", 0.0)
                        ))
                    self._current_index = data.get("current_index", -1)
                logger.info(f"Loaded {len(self._queue)} local queue items from Redis")
        except Exception as e:
            logger.error(f"Error loading local queue from Redis: {e}")
"""

# Insert methods after __init__
content = re.sub(r'(\s+def remove_audio_callback)', r'\n' + save_load_methods + r'\1', content)

# Inject save_local_queue into critical modification points
replacements = [
    (r'(self\._broadcast_status\(\)\n\s+return track)', r'\1\n        self.save_local_queue()'),
    (r'(self\._queue\.pop\(index\)\n\s+self\._broadcast_status\(\))', r'\1\n            self.save_local_queue()'),
    (r'(self\._current_index \+= 1\n\n\s+self\._broadcast_status\(\))', r'\1\n            self.save_local_queue()'),
    (r'(self\.redis_sync\.delete\("radio_queue"\)\n\s+self\._broadcast_status\(\))', r'\1\n            self.save_local_queue()'),
    (r'(self\._queue\.append\(track\)\n\s+except Exception as e:)', r'self._queue.append(track)\n                                self.save_local_queue()\n                            except Exception as e:'),
    (r'(self\._current_index = 0\n\s+self\._broadcast_status\(\))', r'\1\n            self.save_local_queue()'),
]

for old, new in replacements:
    content = re.sub(old, new, content)

with open("app/engine/radio_engine.py", "w") as f:
    f.write(content)
