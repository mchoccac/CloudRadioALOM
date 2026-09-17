import av
import numpy as np
import io

output = io.BytesIO()
container = av.open(output, mode="w", format="mp3")
stream = container.add_stream("mp3", rate=44100)

sample_rate = 44100
resampler = av.AudioResampler(format=stream.codec_context.format, layout='stereo', rate=sample_rate)

for i in range(3):
    chunk = np.zeros((1, 4096), dtype=np.float32)
    frame = av.AudioFrame.from_ndarray(chunk, format='flt', layout='stereo')
    frame.sample_rate = sample_rate
    for r_frame in resampler.resample(frame):
        for packet in stream.encode(r_frame):
            container.mux(packet)
    
    data = output.getvalue()
    print(f"Iteration {i}: data size = {len(data)}")
    if data:
        is_zeros = data[:10] == (b'\x00' * 10)
        print(f"  Starts with zeros: {is_zeros}")
        output.seek(0)
        output.truncate(0)
