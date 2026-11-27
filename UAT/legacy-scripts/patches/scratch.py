import av
import numpy as np

# Create a dummy frame
frame = av.AudioFrame(format='fltp', layout='stereo', samples=1024)
resampler = av.audio.resampler.AudioResampler(format='s16', layout='stereo', rate=44100)
resampled_frames = resampler.resample(frame)

for r in resampled_frames:
    arr = r.to_ndarray()
    print("Format s16:", arr.shape)

resampler_p = av.audio.resampler.AudioResampler(format='s16p', layout='stereo', rate=44100)
resampled_frames_p = resampler_p.resample(frame)

for r in resampled_frames_p:
    arr = r.to_ndarray()
    print("Format s16p:", arr.shape)
