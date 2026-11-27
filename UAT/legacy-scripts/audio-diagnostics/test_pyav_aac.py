import av
import numpy as np
import io

def test_aac():
    container = av.open("memory:", mode="w", format="adts")
    stream = container.add_stream("aac", rate=44100)
    stream.bit_rate = 128000
    
    # Generate 1 sec of silence
    chunk = np.zeros((44100, 2), dtype=np.float32)
    chunk_s16 = (chunk * 32767).astype(np.int16).T
    
    frame = av.AudioFrame.from_ndarray(chunk_s16, format='s16', layout='stereo')
    frame.sample_rate = 44100
    
    try:
        for packet in stream.encode(frame):
            print("Successfully encoded AAC packet, size:", len(bytes(packet)))
            break
        print("Test passed.")
    except Exception as e:
        print("Error:", e)

test_aac()
