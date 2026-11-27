import numpy as np

# Mono chunk
mono = np.array([1, 2, 3])
stereo = np.column_stack((mono, mono))
print("Stereo shape:", stereo.shape)
print("Stereo data:\n", stereo)
packed = stereo.reshape(1, -1)
print("Packed shape:", packed.shape)
print("Packed data:\n", packed)
