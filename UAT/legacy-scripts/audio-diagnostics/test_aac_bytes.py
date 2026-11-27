import av
import numpy as np

container = av.open("memory:", mode="w", format="adts")
stream = container.add_stream("aac", rate=44100)
resampler = av.AudioResampler(format=stream.codec_context.format, layout='stereo', rate=44100)

audio = np.zeros((1, 2048), dtype=np.float32)
frame = av.AudioFrame.from_ndarray(audio, format='flt', layout='stereo')
frame.sample_rate = 44100

for r_frame in resampler.resample(frame):
    for packet in stream.encode(r_frame):
        b = bytes(packet)
        print("Packet size:", len(b))
        print("Starts with ADTS sync (0xFF 0xF1 or 0xFF 0xF9):", b[0] == 0xff and (b[1] & 0xf0) == 0xf0)
for packet in stream.encode(None):
    b = bytes(packet)
    print("Flush packet size:", len(b))
    print("Starts with ADTS sync:", b[0] == 0xff and (b[1] & 0xf0) == 0xf0)
