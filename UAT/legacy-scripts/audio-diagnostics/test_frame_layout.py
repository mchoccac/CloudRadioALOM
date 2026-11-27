import av
import numpy as np

# Create array: [1, 2, 3, 4]
# If it's packed stereo, L=[1, 3], R=[2, 4]
# If it's interpreted as planar, L=[1, 2], R=[3, 4] (if shape is 2, 2)
# If shape is (1, 4), what does it do?
chunk = np.array([1, 2, 3, 4], dtype=np.float32).reshape(1, -1)
frame = av.AudioFrame.from_ndarray(chunk, format='flt', layout='stereo')

plane_L = np.frombuffer(frame.planes[0], dtype=np.float32)
if len(frame.planes) > 1:
    plane_R = np.frombuffer(frame.planes[1], dtype=np.float32)
else:
    plane_R = None

print("Format packed?:", frame.format.is_packed)
print("Plane 0:", plane_L)
print("Plane 1:", plane_R)

# Also test from_ndarray with planar format explicitly
chunk_planar = np.array([[1, 3], [2, 4]], dtype=np.float32)
frame_p = av.AudioFrame.from_ndarray(chunk_planar, format='fltp', layout='stereo')
print("Planar Plane 0:", np.frombuffer(frame_p.planes[0], dtype=np.float32))
print("Planar Plane 1:", np.frombuffer(frame_p.planes[1], dtype=np.float32))
