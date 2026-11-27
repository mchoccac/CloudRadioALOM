import av
import io
container = av.open(io.BytesIO(), mode="w", format="mp3")
stream = container.add_stream("mp3", rate=44100)
print("MP3 channels:", stream.channels)
print("MP3 layout:", stream.layout)
