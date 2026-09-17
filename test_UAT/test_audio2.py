import av
import numpy as np

# Generate a 1000 Hz sine wave for 0.5 seconds
sample_rate = 44100
t = np.linspace(0, 0.5, int(sample_rate * 0.5), endpoint=False)
audio = np.sin(2 * np.pi * 1000 * t)  # mono

# Convert to stereo (samples, 2)
chunk = np.column_stack((audio, audio))

# Format to s16 planar (PyAV default for many codecs)
# Let's try format='s16' (packed)
chunk_s16 = (chunk * 32767).astype(np.int16)
chunk_packed = chunk_s16.reshape(1, -1)
frame_packed = av.AudioFrame.from_ndarray(chunk_packed, format='s16', layout='stereo')
frame_packed.sample_rate = sample_rate

# Let's also try format='s16p' (planar)
chunk_planar = chunk_s16.T.copy() # (2, samples)
frame_planar = av.AudioFrame.from_ndarray(chunk_planar, format='s16p', layout='stereo')
frame_planar.sample_rate = sample_rate

print("Packed frame samples:", frame_packed.samples)
print("Planar frame samples:", frame_planar.samples)

