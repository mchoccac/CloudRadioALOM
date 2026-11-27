import av
import numpy as np

# Simulate incoming chunk from PyAudio/SoundFile (samples, channels)
chunk = np.zeros((2048, 2), dtype=np.int16)

try:
    # Option 1: s16 packed
    chunk_packed = chunk.reshape(1, -1)
    f_packed = av.AudioFrame.from_ndarray(chunk_packed, format='s16', layout='stereo')
    print("Option 1 (1, 4096) s16: SUCCESS")
except Exception as e:
    print("Option 1 (1, 4096) s16: FAILED", e)

try:
    # Option 2: s16p planar
    chunk_planar = chunk.T.copy() # Need copy to be contiguous?
    f_planar = av.AudioFrame.from_ndarray(chunk_planar, format='s16p', layout='stereo')
    print("Option 2 (2, 2048) s16p: SUCCESS")
except Exception as e:
    print("Option 2 (2, 2048) s16p: FAILED", e)

