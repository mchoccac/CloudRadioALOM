import av
import io
container = av.open(io.BytesIO(), mode="w", format="adts")
stream = container.add_stream("aac", rate=44100)
print("AAC expected format:", stream.codec_context.format.name)
