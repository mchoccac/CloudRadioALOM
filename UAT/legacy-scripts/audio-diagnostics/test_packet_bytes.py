import av
import numpy as np

sample_rate = 44100
t = np.linspace(0, 1, int(sample_rate * 1), endpoint=False)
audio = np.sin(2 * np.pi * 440 * t).astype(np.float32)
chunk = np.column_stack((audio, audio)).reshape(1, -1)

codec = av.Codec('mp3', 'w')
stream = av.CodecContext.create('mp3', 'w')
stream.sample_rate = sample_rate
stream.layout = 'stereo'

resampler = av.AudioResampler(format=stream.format, layout='stereo', rate=sample_rate)
frame = av.AudioFrame.from_ndarray(chunk, format='flt', layout='stereo')
frame.sample_rate = sample_rate

with open("test_packets.mp3", "wb") as f:
    for r_frame in resampler.resample(frame):
        for packet in stream.encode(r_frame):
            f.write(packet.to_bytes())
    for packet in stream.encode(None):
        f.write(packet.to_bytes())

print("Done")
