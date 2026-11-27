import av
import numpy as np

# Test 4: (samples * channels)
try:
    chunk4 = np.zeros(2048 * 2, dtype=np.int16)
    f4 = av.AudioFrame.from_ndarray(chunk4, format='s16', layout='stereo')
    print("Test 4 (4096,): SUCCESS")
except Exception as e:
    print("Test 4 (4096,): FAILED", e)

# Test 5: (1, samples * channels)
try:
    chunk5 = np.zeros((1, 2048 * 2), dtype=np.int16)
    f5 = av.AudioFrame.from_ndarray(chunk5, format='s16', layout='stereo')
    print("Test 5 (1, 4096): SUCCESS")
except Exception as e:
    print("Test 5 (1, 4096): FAILED", e)

