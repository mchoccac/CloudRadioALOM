import av
import numpy as np

# Test 1: (samples, channels)
try:
    chunk1 = np.zeros((2048, 2), dtype=np.int16)
    f1 = av.AudioFrame.from_ndarray(chunk1, format='s16', layout='stereo')
    print("Test 1 (2048, 2): SUCCESS")
except Exception as e:
    print("Test 1 (2048, 2): FAILED", e)

# Test 2: (channels, samples)
try:
    chunk2 = np.zeros((2, 2048), dtype=np.int16)
    f2 = av.AudioFrame.from_ndarray(chunk2, format='s16', layout='stereo')
    print("Test 2 (2, 2048): SUCCESS")
except Exception as e:
    print("Test 2 (2, 2048): FAILED", e)

# Test 3: (channels, samples) but planar
try:
    chunk3 = np.zeros((2, 2048), dtype=np.int16)
    f3 = av.AudioFrame.from_ndarray(chunk3, format='s16p', layout='stereo')
    print("Test 3 s16p (2, 2048): SUCCESS")
except Exception as e:
    print("Test 3 s16p (2, 2048): FAILED", e)

