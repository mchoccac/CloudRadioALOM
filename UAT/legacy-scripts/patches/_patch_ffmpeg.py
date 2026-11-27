ca#!/usr/bin/env python3
"""Patch tts_announcer.py to add ffmpeg post-processing."""

with open('backend/app/services/tts_announcer.py', 'r') as f:
    content = f.read()

# 1. Add _postprocess_wav function before synthesize_tts
old = "async def synthesize_tts(phrase: str, config: dict) -> Optional[str]:"
new = """def _postprocess_wav(wav_path: str) -> str:
    \"\"\"
    Post-process TTS WAV with ffmpeg: trim silence, normalize loudness, and compress.

    This eliminates gaps/silences between words and ensures consistent volume,
    preventing the "volume pumping" effect when the ducked music bed becomes
    audible during TTS pauses.

    Args:
        wav_path: Path to the raw Piper-generated WAV file.

    Returns:
        Path to the processed WAV file (same as input if ffmpeg fails).
    \"\"\"
    try:
        processed_path = wav_path.replace(".wav", "_proc.wav")

        # ffmpeg filter chain:
        # 1. silenceremove: trim leading/trailing silence (threshold -50dB)
        # 2. loudnorm: normalize integrated loudness to -16 LUFS (broadcast standard)
        # 3. acompressor: smooth out volume peaks (ratio 4:1, threshold -18dB)
        cmd = [
            "ffmpeg", "-y", "-i", wav_path,
            "-af", (
                "silenceremove=start_periods=1:start_threshold=-50dB:start_silence=0.05,"
                "silenceremove=stop_periods=1:stop_threshold=-50dB:stop_silence=0.05,"
                "loudnorm=I=-16:LRA=7:TP=-1.5,"
                "acompressor=threshold=-18dB:ratio=4:attack=5:release=100"
            ),
            "-ar", "44100",
            "-sample_fmt", "s16",
            "-ac", "1",
            processed_path,
        ]

        result = subprocess.run(cmd, capture_output=True, timeout=30)

        if result.returncode == 0 and os.path.exists(processed_path) and os.path.getsize(processed_path) > 100:
            logger.info(f"TTS WAV post-processed: {wav_path} -> {processed_path} ({os.path.getsize(processed_path)} bytes)")
            # Remove the original raw WAV
            try:
                os.unlink(wav_path)
            except Exception:
                pass
            return processed_path
        else:
            stderr = result.stderr.decode("utf-8", errors="replace")[:300]
            logger.warning(f"ffmpeg post-processing failed (rc={result.returncode}): {stderr}")
            # Fall back to original
            if os.path.exists(processed_path):
                try:
                    os.unlink(processed_path)
                except Exception:
                    pass
            return wav_path

    except FileNotFoundError:
        logger.warning("ffmpeg not found, skipping TTS WAV post-processing")
        return wav_path
    except subprocess.TimeoutExpired:
        logger.warning("ffmpeg timed out, skipping TTS WAV post-processing")
        return wav_path
    except Exception as e:
        logger.warning(f"ffmpeg post-processing error: {e}, skipping")
        return wav_path


async def synthesize_tts(phrase: str, config: dict) -> Optional[str]:"""

content = content.replace(old, new, 1)

# 2. Add post-processing call after WAV is generated
old = """        wav_size = os.path.getsize(tmp_wav_path)
        logger.info(f"TTS WAV generated: {tmp_wav_path} ({wav_size} bytes)")
        return tmp_wav_path"""

new = """        wav_size = os.path.getsize(tmp_wav_path)
        logger.info(f"TTS WAV generated: {tmp_wav_path} ({wav_size} bytes)")

        # Post-process with ffmpeg: trim silence, normalize, compress
        processed_path = _postprocess_wav(tmp_wav_path)
        if processed_path != tmp_wav_path:
            logger.info(f"TTS WAV post-processed: {processed_path}")
        return processed_path"""

content = content.replace(old, new, 1)

with open('backend/app/services/tts_announcer.py', 'w') as f:
    f.write(content)

print('Done - ffmpeg post-processing added')
