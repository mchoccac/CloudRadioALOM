import av
import numpy as np
import logging
from typing import List

logger = logging.getLogger(__name__)

def generate_waveform_peaks(filepath: str, num_peaks: int = 100) -> List[float]:
    """
    Reads an audio file and generates a low-resolution envelope (waveform)
    represented by `num_peaks` floating point values between 0.0 and 1.0.
    """
    try:
        # Increase probesize and analyzeduration to handle large embedded cover art
        container = None
        for meta_encoding in ['utf-8', 'latin-1']:
            try:
                container = av.open(filepath,
                    options={'probesize': '50000000', 'analyzeduration': '50000000'},
                    metadata_encoding=meta_encoding)
                break
            except UnicodeError:
                continue
            except Exception:
                raise
        if container is None:
            raise RuntimeError(f"Failed to open {filepath} with any metadata encoding")
        if not container.streams.audio:
            logger.warning(f"No audio stream found in {filepath}")
            container.close()
            return [0.0] * num_peaks

        stream = container.streams.audio[0]
        
        # Estimate duration and frames
        duration_s = stream.duration * stream.time_base if stream.duration else 0
        if not duration_s:
            # Fallback if container has duration
            duration_s = container.duration / av.time_base if container.duration else 0
            
        if duration_s <= 0:
            logger.warning(f"Could not determine duration for {filepath}")
            # We don't return early here; we can still try to read it until EOF or max frames
            
        all_peaks = []
        try:
            for frame in container.decode(stream):
                arr = frame.to_ndarray()
                if len(arr.shape) > 1:
                    # Average across channels to make mono
                    arr = arr.mean(axis=0)
                
                # Get max amplitude in this frame
                frame_max = np.abs(arr).max()
                # Normalize frame_max (16-bit PCM is 32768)
                # Depending on format (some return float, some int16)
                if arr.dtype == np.int16:
                    frame_max = frame_max / 32768.0
                elif arr.dtype == np.int32:
                    frame_max = frame_max / 2147483648.0
                    
                all_peaks.append(float(frame_max))
                
                # Limit total frames decoded to avoid OOM for huge files (e.g. max 5 hours at 40fps)
                if len(all_peaks) > 500000:
                    break
        except Exception as e:
            logger.debug(f"Stopped decoding {filepath} early due to error: {e}")
                
        container.close()

        if not all_peaks:
            return [0.0] * num_peaks

        # Downsample the collected frame peaks into exactly `num_peaks` buckets
        peaks_array = np.array(all_peaks)
        bucket_size = max(1, len(peaks_array) // num_peaks)
        
        downsampled = []
        for i in range(num_peaks):
            start = i * bucket_size
            end = start + bucket_size
            if i == num_peaks - 1:
                end = len(peaks_array)  # grab the rest
                
            chunk = peaks_array[start:end]
            if len(chunk) > 0:
                # Max is better for visual peaks
                downsampled.append(float(np.max(chunk)))
            else:
                downsampled.append(0.0)
                
        # Normalize the whole array so the loudest part is 1.0
        max_val = max(downsampled) if downsampled else 0
        if max_val > 0:
            downsampled = [min(1.0, val / max_val) for val in downsampled]
            
        return downsampled

    except Exception as e:
        logger.error(f"Error generating waveform for {filepath}: {e}")
        return [0.0] * num_peaks
