import redis.asyncio as redis
from app.config import settings
import logging

logger = logging.getLogger(__name__)

# Global instance
redis_client = None

async def init_redis():
    global redis_client
    redis_url = f"redis://{settings.redis_host}:{settings.redis_port}"
    redis_client = redis.from_url(redis_url, decode_responses=True, max_connections=100)
    logger.info(f"Connected to Redis at {redis_url}")
    return redis_client

async def close_redis():
    global redis_client
    if redis_client:
        await redis_client.aclose()
        logger.info("Redis connection closed")

def get_redis():
    return redis_client
