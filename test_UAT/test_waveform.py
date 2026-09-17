import sys
import numpy as np
import av

def generate_waveform(filename, num_buckets=100):
    try:
        container = av.open(filename)
        stream = container.streams.audio[0]
        peaks = []
        for frame in container.decode(stream):
            arr = frame.to_ndarray()
            # typically [channels, samples]
            if len(arr.shape) > 1:
                arr = arr.mean(axis=0)  # mix to mono
            peaks.append(np.abs(arr).max())
            if len(peaks) > 500: break # just test reading a bit
        print("Success reading frames")
        return True
    except Exception as e:
        print("Error:", e)
        return False

generate_waveform('/audio/01_Track.mp3') # if exists
