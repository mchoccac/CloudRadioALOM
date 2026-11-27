import asyncio
import av
import numpy as np
import io

async def test_encode():
    sample_rate = 44100
    t = np.linspace(0, 10, int(sample_rate * 10), endpoint=False)
    audio = np.sin(2 * np.pi * 440 * t).astype(np.float32)
    chunk = np.column_stack((audio, audio))
    
    # Simulate chunking
    chunk_size = 1024
    
    output = io.BytesIO()
    container = av.open(output, mode="w", format="mp3")
    stream = container.add_stream("mp3", rate=sample_rate)
    resampler = av.AudioResampler(format=stream.codec_context.format, layout='stereo', rate=sample_rate)
    
    with open("test_dump.mp3", "wb") as f:
        for i in range(0, len(chunk), chunk_size):
            c = chunk[i:i+chunk_size]
            c_flt = c.reshape(1, -1)
            frame = av.AudioFrame.from_ndarray(c_flt, format='flt', layout='stereo')
            frame.sample_rate = sample_rate
            
            for r_frame in resampler.resample(frame):
                for packet in stream.encode(r_frame):
                    container.mux(packet)
            
            data = output.getvalue()
            if data:
                f.write(data)
                output.seek(0)
                output.truncate(0)
                
        for packet in stream.encode(None):
            container.mux(packet)
        data = output.getvalue()
        if data:
            f.write(data)
            
asyncio.run(test_encode())
