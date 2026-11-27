import av
import numpy as np
import io
import subprocess

sample_rate = 44100
t = np.linspace(0, 1, int(sample_rate * 1), endpoint=False)
audio = np.sin(2 * np.pi * 440 * t).astype(np.float32)
chunk = np.column_stack((audio, audio))

chunk_flt = chunk.astype(np.float32)
chunk_flt = chunk_flt.reshape(1, -1)

container = av.open("test_pitch.mp3", mode="w", format="mp3")
stream = container.add_stream("mp3", rate=sample_rate)
resampler = av.AudioResampler(format=stream.codec_context.format, layout='stereo', rate=sample_rate)

frame = av.AudioFrame.from_ndarray(chunk_flt, format='flt', layout='stereo')
frame.sample_rate = sample_rate

for r_frame in resampler.resample(frame):
    for packet in stream.encode(r_frame):
        container.mux(packet)
for packet in stream.encode(None):
    container.mux(packet)
container.close()

# Use ffmpeg to detect the frequency!
# Since it's a sine wave, we can just look at zero crossings!
