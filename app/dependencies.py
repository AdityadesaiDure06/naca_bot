from functools import lru_cache
from services.neo4j_service import Neo4jService
from services.llm_service import LLMService
from services.conversation_manager import ConversationManager
from utils.cache_manager import CacheManager
from config import get_settings
import redis
import json
from typing import Optional
from app.models.session import Session
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


# Global service instances
_neo4j_service: Optional[Neo4jService] = None
_llm_service: Optional[LLMService] = None
_conversation_manager: Optional[ConversationManager] = None
_cache_manager: Optional[CacheManager] = None
_session_store: Optional[redis.Redis] = None


def get_neo4j_service() -> Neo4jService:
    """Get Neo4j service singleton"""
    global _neo4j_service
    if _neo4j_service is None:
        _neo4j_service = Neo4jService()
    return _neo4j_service


def get_llm_service() -> LLMService:
    """Get LLM service singleton"""
    global _llm_service
    if _llm_service is None:
        _llm_service = LLMService()
    return _llm_service


def get_conversation_manager() -> ConversationManager:
    """Get conversation manager singleton"""
    global _conversation_manager
    if _conversation_manager is None:
        neo4j = get_neo4j_service()
        llm = get_llm_service()
        _conversation_manager = ConversationManager(neo4j, llm)
    return _conversation_manager


def get_cache_manager() -> CacheManager:
    """Get cache manager singleton"""
    global _cache_manager
    if _cache_manager is None:
        _cache_manager = CacheManager()
    return _cache_manager


def get_session_store() -> redis.Redis:
    """Get Redis session store"""
    global _session_store
    if _session_store is None:
        try:
            _session_store = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB + 1,  # Use different DB for sessions
                password=settings.REDIS_PASSWORD,
                decode_responses=True,
                socket_connect_timeout=5
            )
            _session_store.ping()
        except Exception as e:
            logger.error(f"Redis session store connection failed: {e}")
            raise
    return _session_store


def get_session(session_id: str) -> Session:
    """Get or create session"""
    store = get_session_store()
    
    try:
        session_data = store.get(f"session:{session_id}")
        
        if session_data:
            # Load existing session
            session = Session.from_dict(json.loads(session_data))
            logger.info(f"Loaded session: {session_id}")
        else:
            # Create new session
            session = Session(session_id=session_id)
            logger.info(f"Created new session: {session_id}")
        
        return session
    
    except Exception as e:
        logger.error(f"Session retrieval error: {e}")
        # Return new session on error
        return Session(session_id=session_id)


def save_session(session: Session):
    """Save session to Redis"""
    store = get_session_store()
    
    try:
        session_data = json.dumps(session.to_dict(), default=str)
        store.setex(
            f"session:{session.session_id}",
            settings.SESSION_TIMEOUT,
            session_data
        )
        logger.info(f"Saved session: {session.session_id}")
    
    except Exception as e:
        logger.error(f"Session save error: {e}")


def cleanup_services():
    """Cleanup all services"""
    global _neo4j_service, _llm_service, _conversation_manager
    
    if _neo4j_service:
        _neo4j_service.close()
        _neo4j_service = None
    
    _llm_service = None
    _conversation_manager = None
    _cache_manager = None