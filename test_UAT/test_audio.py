import av
import numpy as np

# Generate a 440 Hz sine wave for 2 seconds
sample_rate = 44100
t = np.linspace(0, 2, int(sample_rate * 2), endpoint=False)
audio = np.sin(2 * np.pi * 440 * t)  # mono

# Convert to stereo
chunk = np.column_stack((audio, audio))

# Format to S16LE
chunk_s16 = (chunk * 32767).astype(np.int16)
chunk_s16 = chunk_s16.reshape(1, -1)

# Encode
container = av.open("test.mp3", mode="w", format="mp3")
stream = container.add_stream("mp3", rate=sample_rate)
frame = av.AudioFrame.from_ndarray(chunk_s16, format='s16', layout='stereo')
frame.sample_rate = sample_rate

for packet in stream.encode(frame):
    container.mux(packet)
for packet in stream.encode(None):
    container.mux(packet)
container.close()
print("Done")
