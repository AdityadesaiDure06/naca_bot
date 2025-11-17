import redis
import json
import hashlib
from typing import Any, Optional
from config import get_settings
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


class CacheManager:
    """Manage Redis cache for query results"""
    
    def __init__(self):
        try:
            self.redis_client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB,
                password=settings.REDIS_PASSWORD,
                decode_responses=True,
                socket_connect_timeout=5
            )
            # Test connection
            self.redis_client.ping()
            self.enabled = True
            logger.info("Redis cache enabled")
        except Exception as e:
            logger.warning(f"Redis cache disabled: {e}")
            self.redis_client = None
            self.enabled = False
    
    def _generate_key(self, prefix: str, **kwargs) -> str:
        """Generate cache key from parameters"""
        key_data = json.dumps(kwargs, sort_keys=True)
        hash_key = hashlib.md5(key_data.encode()).hexdigest()
        return f"{prefix}:{hash_key}"
    
    def get(self, key: str) -> Optional[Any]:
        """Get cached value"""
        if not self.enabled:
            return None
        
        try:
            value = self.redis_client.get(key)
            if value:
                return json.loads(value)
        except Exception as e:
            logger.error(f"Cache get error: {e}")
        
        return None
    
    def set(self, key: str, value: Any, ttl: int = None):
        """Set cached value with TTL"""
        if not self.enabled:
            return
        
        try:
            ttl = ttl or settings.CACHE_TTL
            self.redis_client.setex(
                key,
                ttl,
                json.dumps(value, default=str)
            )
        except Exception as e:
            logger.error(f"Cache set error: {e}")
    
    def delete(self, key: str):
        """Delete cached value"""
        if not self.enabled:
            return
        
        try:
            self.redis_client.delete(key)
        except Exception as e:
            logger.error(f"Cache delete error: {e}")
    
    def clear_pattern(self, pattern: str):
        """Clear all keys matching pattern"""
        if not self.enabled:
            return
        
        try:
            keys = self.redis_client.keys(pattern)
            if keys:
                self.redis_client.delete(*keys)
        except Exception as e:
            logger.error(f"Cache clear error: {e}")
    
    def cache_query_result(self, query_params: dict, result: Any):
        """Cache query result"""
        key = self._generate_key("query", **query_params)
        self.set(key, result)
    
    def get_cached_query(self, query_params: dict) -> Optional[Any]:
        """Get cached query result"""
        key = self._generate_key("query", **query_params)
        return self.get(key)