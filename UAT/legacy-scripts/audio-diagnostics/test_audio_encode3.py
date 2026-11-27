import av
import numpy as np

resampler = av.AudioResampler(format='fltp', layout='stereo', rate=44100)

sample_rate = 44100
t = np.linspace(0, 0.5, int(sample_rate * 0.5), endpoint=False)
audio = np.sin(2 * np.pi * 1000 * t).astype(np.float32)  # float32!

chunk = np.column_stack((audio, audio)).reshape(1, -1)
frame = av.AudioFrame.from_ndarray(chunk, format='flt', layout='stereo')
frame.sample_rate = 44100

resampled_frame = resampler.resample(frame)[0] # resample() returns a list of frames
print("Resampled format:", resampled_frame.format.name)
print("Resampled layout:", resampled_frame.layout.name)
