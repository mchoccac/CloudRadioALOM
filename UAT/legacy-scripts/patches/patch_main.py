import re

with open("app/main.py", "r") as f:
    content = f.read()

replacement = """
    # Initialize Redis
    await init_redis()

    from app.engine.radio_engine import get_engine
    engine = get_engine()
    engine.load_local_queue()
"""

content = re.sub(r'# Initialize Redis\n\s+await init_redis\(\)', replacement, content)

with open("app/main.py", "w") as f:
    f.write(content)
