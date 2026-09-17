import av
import numpy as np
import time

sample_rate = 44100
# 1 minute of audio in 23ms chunks
num_chunks = int(60 / 0.023)
chunk = np.zeros((1024, 2), dtype=np.float32)
chunk_flt = chunk.reshape(1, -1)

container = av.open("memory:", mode="w", format="mp3")
stream = container.add_stream("mp3", rate=sample_rate)
resampler = av.AudioResampler(format=stream.codec_context.format, layout='stereo', rate=sample_rate)

frame = av.AudioFrame.from_ndarray(chunk_flt, format='flt', layout='stereo')
frame.sample_rate = sample_rate

start = time.time()
for _ in range(num_chunks):
    for r_frame in resampler.resample(frame):
        for packet in stream.encode(r_frame):
            pass
end = time.time()
print(f"Encoded 60s of audio in {end - start:.3f} seconds.")
