import av
import numpy as np

# 1000 frames of stereo audio (2000 samples total)
chunk_flt = np.zeros((1, 2000), dtype=np.float32)

frame = av.AudioFrame.from_ndarray(chunk_flt, format='flt', layout='stereo')
print("Frame samples:", frame.samples)
print("Frame channels:", len(frame.layout.channels))
