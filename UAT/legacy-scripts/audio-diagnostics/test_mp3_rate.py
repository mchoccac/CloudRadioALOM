import av
import io
container = av.open(io.BytesIO(), mode="w", format="mp3")
stream = container.add_stream("mp3", rate=44100)
print("stream rate:", stream.codec_context.sample_rate)
