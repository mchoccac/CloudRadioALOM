import av
import numpy as np
import io

output = io.BytesIO()
# av.open can accept file-like objects in 'w' mode
container = av.open(output, mode="w", format="adts")
stream = container.add_stream("aac", rate=44100)
stream.bit_rate = 128000

chunk = np.zeros((1, 4096), dtype=np.int16)
frame = av.AudioFrame.from_ndarray(chunk, format='s16', layout='stereo')
frame.sample_rate = 44100

for packet in stream.encode(frame):
    container.mux(packet)

data = output.getvalue()
print("Muxed data size:", len(data))
print("First bytes:", data[:10].hex() if len(data) > 0 else "Empty")
