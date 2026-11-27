import av
import numpy as np
import io

output = io.BytesIO()
container = av.open(output, mode="w", format="mp3")
stream = container.add_stream("mp3", rate=44100)

print("Encoder expected format:", stream.codec_context.format.name)
