#session_service.py 

import redis
import json
import uuid
import asyncio
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
from contextlib import asynccontextmanager
from app.config import get_settings
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


class SessionContext:
    """
    Persistent context that survives across queries in a session
    Stores indicators, location, year, month, and chart preferences
    """
    
    def __init__(self):
        self.indicator_keys: List[int] = []
        self.indicator_names: List[str] = []
        self.location: Optional[Dict[str, str]] = None
        self.year: Optional[int] = None
        self.month: Optional[List[str]] = None
        self.start_year: Optional[int] = None
        self.end_year: Optional[int] = None
        self.chart_type: Optional[str] = None
        self.last_updated: Optional[str] = None
    
    def update_indicators(self, keys: List[int], names: Optional[List[str]] = None, preserve_existing: bool = True):
        """
        Update indicator context
        Args:
            keys: List of indicator keys to set
            names: Optional list of indicator names to set
            preserve_existing: If True, preserve existing indicators when no new ones provided
        """
        if preserve_existing and not keys and not names and (self.indicator_keys or self.indicator_names):
            # Keep existing context if no new indicators provided
            logger.info(f"💾 Context: Preserving existing indicators: keys={self.indicator_keys}, names={self.indicator_names}")
            return

        self.indicator_keys = keys
        if names:
            self.indicator_names = names
        self.last_updated = "indicators"
        logger.info(f"💾 Context: Updated indicators to keys={keys}, names={names}")
    
    def update_location(self, location: Optional[Dict[str, str]]):
        """Update location context"""
        if location is not None:
            self.location = location
            self.last_updated = "location"
            logger.info(f"💾 Context: Updated location to {location}")
    
    def update_time(
        self, 
        year: Optional[int] = None, 
        month: Optional[List[str]] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None
    ):
        """Update time context"""
        if year is not None:
            if isinstance(year, str) and year.lower() in ["all_years", "all", "all years"]:
                logger.info(f"🔧 Converting '{year}' to None (no year filter)")
                self.year = None
            else:
                self.year = year
        
        if month is not None:
            if not isinstance(month, list):
                month = [month]
            self.month = month
        
        if start_year is not None:
            if isinstance(start_year, str) and start_year.lower() in ["all_years", "all"]:
                self.start_year = None
            else:
                self.start_year = start_year
        
        if end_year is not None:
            if isinstance(end_year, str) and end_year.lower() in ["all_years", "all"]:
                self.end_year = None
            else:
                self.end_year = end_year
        
        self.last_updated = "time"
        logger.info(f"💾 Context: Updated time to year={self.year}, month={self.month}, start={self.start_year}, end={self.end_year}")
    
    def update_chart_type(self, chart_type: Optional[str]):
        """Update chart type preference"""
        if chart_type is not None:
            self.chart_type = chart_type
            self.last_updated = "chart_type"
            logger.info(f"💾 Context: Updated chart type to {chart_type}")
    
    def clear(self, preserve_location: bool = False, preserve_chart_type: bool = False, preserve_indicators: bool = False):
        """
        Clear context with options to preserve certain aspects
        Args:
            preserve_location: If True, keep location context
            preserve_chart_type: If True, keep chart type preference
            preserve_indicators: If True, keep indicator context
        """
        old_location = self.location if preserve_location else None
        old_chart_type = self.chart_type if preserve_chart_type else None
        old_indicator_keys = self.indicator_keys if preserve_indicators else []
        old_indicator_names = self.indicator_names if preserve_indicators else []
        
        self.__init__()
        
        if preserve_location:
            self.location = old_location
        if preserve_chart_type:
            self.chart_type = old_chart_type
        if preserve_indicators:
            self.indicator_keys = old_indicator_keys
            self.indicator_names = old_indicator_names
            
        logger.info("💾 Context: Cleared context" + 
                   (", preserved location" if preserve_location else "") +
                   (", preserved chart type" if preserve_chart_type else "") +
                   (", preserved indicators" if preserve_indicators else ""))

    def has_context(self) -> bool:
        """Check if any context exists"""
        return bool(
            self.indicator_keys or 
            self.location or 
            self.year is not None or 
            self.start_year is not None
        )
    
    def to_dict(self) -> Dict[str, Any]:
        """Export context as dict"""
        return {
            "indicator_keys": self.indicator_keys,
            "indicator_names": self.indicator_names,
            "location": self.location,
            "year": self.year,
            "month": self.month,
            "start_year": self.start_year,
            "end_year": self.end_year,
            "chart_type": self.chart_type,
            "last_updated": self.last_updated,
            "has_context": self.has_context()
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "SessionContext":
        """Create context from dictionary with backward compatibility"""
        context = cls()
        context.indicator_keys = data.get("indicator_keys", [])
        context.indicator_names = data.get("indicator_names", [])
        context.location = data.get("location")
        context.year = data.get("year")
        
        # Handle month with backward compatibility
        month_data = data.get("month")
        if month_data is not None:
            if isinstance(month_data, list):
                context.month = month_data
            else:
                context.month = [month_data]
        else:
            old_months = data.get("months")
            if old_months is not None:
                if isinstance(old_months, list):
                    context.month = old_months
                else:
                    context.month = [old_months]
                logger.info(f"🔄 Migrated old 'months' field: {context.month}")
        
        context.start_year = data.get("start_year")
        context.end_year = data.get("end_year")
        context.chart_type = data.get("chart_type")
        context.last_updated = data.get("last_updated")
        return context


class Session:
    """Session object with conversation state and persistent context"""
    
    def __init__(self, session_id: str = None):
        self.session_id = session_id or str(uuid.uuid4())
        self.conversation_history: List[Dict[str, Any]] = []
        self.last_query_context: Optional[Dict[str, Any]] = None
        self.clarification_options: Optional[List[Dict[str, Any]]] = None
        self.clarification_count: int = 0
        self.created_at = datetime.utcnow()
        self.last_activity = datetime.utcnow()
        self.metadata: Dict[str, Any] = {}
        self._original_query: Optional[str] = None
        self.context = SessionContext()
    
    def add_message(self, role: str, content: str):
        """Add message to conversation history"""
        self.conversation_history.append({
            "role": role,
            "content": content,
            "timestamp": datetime.utcnow().isoformat()
        })
        
        # Keep only last 20 messages (10 exchanges)
        if len(self.conversation_history) > 20:
            self.conversation_history = self.conversation_history[-20:]
        
        self.last_activity = datetime.utcnow()
    
    def get_persistent_context(self) -> SessionContext:
        """Get the persistent context"""
        return self.context
    
    def update_persistent_context(
        self, 
        indicators: Optional[List[int]] = None,
        indicator_names: Optional[List[str]] = None,
        location: Optional[Dict[str, str]] = None,
        year: Optional[int] = None,
        month: Optional[List[str]] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        chart_type: Optional[str] = None
    ):
        """Update persistent context smartly"""
        if indicators is not None:
            self.context.update_indicators(indicators, indicator_names)
        
        if location is not None:
            self.context.update_location(location)
        
        if any(x is not None for x in [year, month, start_year, end_year]):
            self.context.update_time(year, month, start_year, end_year)
        
        if chart_type is not None:
            self.context.update_chart_type(chart_type)

    def clear_persistent_context(self):
        """Clear persistent context"""
        self.context.clear()
        logger.info(f"🧹 Cleared persistent context for session: {self.session_id}")
    
    def get_conversation_for_llm(self) -> List[Dict[str, str]]:
        """Get conversation history formatted for LLM"""
        return [
            {"role": msg["role"], "content": msg["content"]}
            for msg in self.conversation_history[-10:]
        ]
    
    def get_history(self) -> List[Dict[str, Any]]:
        """Get full conversation history"""
        return self.conversation_history
    
    def set_last_query_context(self, context: Dict[str, Any]):
        """Save last query context"""
        self.last_query_context = context
        self.last_activity = datetime.utcnow()
    
    def get_last_query_context(self) -> Optional[Dict[str, Any]]:
        """Get last query context"""
        return self.last_query_context
    
    # ============================================================================
    # CLARIFICATION METHODS
    # ============================================================================
    
    def set_clarification(self, options: List[Dict[str, Any]]):
        """Set clarification options (legacy method)"""
        self.set_clarification_options(options)
    
    def set_clarification_options(self, options: List[Dict[str, Any]]):
        """Set clarification options and mark session as awaiting clarification"""
        self.clarification_options = options
        self.clarification_count = 0
        self.last_activity = datetime.utcnow()
        logger.info(f"Session {self.session_id}: Set {len(options)} clarification options")
    
    def get_clarification_options(self) -> Optional[List[Dict[str, Any]]]:
        """Get clarification options"""
        return self.clarification_options
    
    def is_awaiting_clarification(self) -> bool:
        """Check if session is awaiting clarification"""
        return self.clarification_options is not None
    
    def clear_clarification(self):
        """Clear clarification state completely"""
        self.clarification_options = None
        self.clarification_count = 0
        self._original_query = None
        self.last_activity = datetime.utcnow()
        logger.info(f"Session {self.session_id}: Cleared clarification state")
    
    def increment_clarification_count(self):
        """Increment clarification attempt count"""
        self.clarification_count += 1
        self.last_activity = datetime.utcnow()
        logger.info(f"Session {self.session_id}: Clarification count = {self.clarification_count}")
    
    def get_clarification_count(self) -> int:
        """Get clarification attempt count"""
        return self.clarification_count
    
    def set_original_query(self, query: str):
        """Store the original query that triggered clarification"""
        self._original_query = query
        self.last_activity = datetime.utcnow()
    
    def get_original_query_before_clarification(self) -> Optional[str]:
        """Get the user's original query before clarification"""
        if self._original_query:
            return self._original_query
        
        for msg in reversed(self.conversation_history):
            if msg["role"] == "user":
                content = msg["content"].lower().strip()
                if not any(word in content for word in ["1", "2", "3", "4", "5", "first", "second"]):
                    return msg["content"]
        
        return None
    
    # ============================================================================
    # METADATA METHODS
    # ============================================================================
    
    def set_metadata(self, key: str, value: Any):
        """Set metadata value"""
        self.metadata[key] = value
        self.last_activity = datetime.utcnow()
    
    def get_metadata(self, key: str, default: Any = None) -> Any:
        """Get metadata value"""
        return self.metadata.get(key, default)
    
    # ============================================================================
    # SERIALIZATION
    # ============================================================================
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert session to dictionary for storage"""
        return {
            "session_id": self.session_id,
            "conversation_history": self.conversation_history,
            "last_query_context": self.last_query_context,
            "clarification_options": self.clarification_options,
            "clarification_count": self.clarification_count,
            "created_at": self.created_at.isoformat(),
            "last_activity": self.last_activity.isoformat(),
            "metadata": self.metadata,
            "_original_query": self._original_query,
            "context": self.context.to_dict()
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Session":
        """Create session from dictionary"""
        session = cls(session_id=data["session_id"])
        session.conversation_history = data.get("conversation_history", [])
        session.last_query_context = data.get("last_query_context")
        session.clarification_options = data.get("clarification_options")
        session.clarification_count = data.get("clarification_count", 0)
        
        try:
            session.created_at = datetime.fromisoformat(data["created_at"])
            session.last_activity = datetime.fromisoformat(data["last_activity"])
        except (KeyError, ValueError) as e:
            logger.warning(f"Error parsing timestamps: {e}")
            session.created_at = datetime.utcnow()
            session.last_activity = datetime.utcnow()
        
        session.metadata = data.get("metadata", {})
        session._original_query = data.get("_original_query")
        
        if "context" in data:
            session.context = SessionContext.from_dict(data["context"])
        
        return session


class SessionService:
    """
    Thread-safe session manager with Redis backend and in-memory fallback
    Implements proper locking and duplicate request prevention
    """
    
    def __init__(self):
        # Initialize memory store FIRST
        self.memory_store: Dict[str, Session] = {}
        
        # Per-session locks for concurrent access protection
        self._session_locks: Dict[str, asyncio.Lock] = {}
        self._locks_lock = asyncio.Lock()  # Lock for managing locks dictionary
        
        # Active processing tracking (prevents duplicate requests)
        self._processing: Dict[str, str] = {}  # session_id -> task_id
        self._processing_lock = asyncio.Lock()
        
        # Initialize Redis
        try:
            self.redis_client = redis.Redis(
                host=settings.REDIS_HOST,
                port=settings.REDIS_PORT,
                db=settings.REDIS_DB + 1,
                password=settings.REDIS_PASSWORD,
                decode_responses=True,
                socket_connect_timeout=5,
                socket_timeout=5
            )
            self.redis_client.ping()
            self.enabled = True
            logger.info("✅ Redis session store connected")
        except Exception as e:
            logger.warning(f"⚠️ Redis connection failed, using in-memory sessions: {e}")
            self.redis_client = None
            self.enabled = False
    
    # ============================================================================
    # LOCK MANAGEMENT (NEW)
    # ============================================================================
    
    async def _get_session_lock(self, session_id: str) -> asyncio.Lock:
        """Get or create a lock for a specific session"""
        async with self._locks_lock:
            if session_id not in self._session_locks:
                self._session_locks[session_id] = asyncio.Lock()
                logger.debug(f"🔐 Created new lock for session: {session_id}")
            return self._session_locks[session_id]
    
    @asynccontextmanager
    async def session_lock(self, session_id: str):
        """
        Context manager for safe session access with automatic locking
        
        Usage:
            async with session_service.session_lock(session_id) as session:
                session.add_message("user", "hello")
                # Will be automatically saved on exit
        """
        lock = await self._get_session_lock(session_id)
        
        async with lock:
            session = self.get_session(session_id)
            try:
                yield session
            finally:
                # Always save session on exit
                self.save_session(session)
                logger.debug(f"🔓 Released lock for session: {session_id}")
    
    # ============================================================================
    # PROCESSING TRACKING (NEW) - Prevents duplicate requests
    # ============================================================================
    
    async def start_processing(self, session_id: str) -> Optional[str]:
        """
        Mark session as processing. Returns task_id if successful, None if already processing.
        
        This prevents multiple concurrent requests for the same session.
        """
        async with self._processing_lock:
            if session_id in self._processing:
                logger.warning(f"⚠️ Session {session_id} is already being processed")
                return None
            
            task_id = str(uuid.uuid4())
            self._processing[session_id] = task_id
            logger.info(f"🚀 Started processing session {session_id} with task {task_id}")
            return task_id
    
    async def finish_processing(self, session_id: str, task_id: str) -> bool:
        """
        Mark session processing as complete. Returns True if this task was the active one.
        """
        async with self._processing_lock:
            if self._processing.get(session_id) == task_id:
                del self._processing[session_id]
                logger.info(f"✅ Finished processing session {session_id} (task {task_id})")
                return True
            else:
                logger.warning(f"⚠️ Task {task_id} tried to finish, but another task is active for session {session_id}")
                return False
    
    def is_processing(self, session_id: str) -> bool:
        """Check if a session is currently being processed"""
        return session_id in self._processing
    
    def get_processing_task_id(self, session_id: str) -> Optional[str]:
        """Get the active task ID for a session"""
        return self._processing.get(session_id)
    
    # ============================================================================
    # CORE SESSION METHODS (UPDATED)
    # ============================================================================
    
    def get_session(self, session_id: str) -> Session:
        """
        Get existing session or create new one
        
        NOTE: For thread-safe operations, use session_lock() context manager instead
        """
        if self.enabled:
            try:
                data = self.redis_client.get(f"session:{session_id}")
                if data:
                    session = Session.from_dict(json.loads(data))
                    logger.debug(f"📥 Loaded session from Redis: {session_id}")
                    return session
            except Exception as e:
                logger.error(f"❌ Redis get error: {e}")
                self.enabled = False
        
        # Check memory store
        if session_id in self.memory_store:
            logger.debug(f"📥 Loaded session from memory: {session_id}")
            return self.memory_store[session_id]
        
        # Create new session
        session = Session(session_id=session_id)
        logger.info(f"✨ Created new session: {session_id}")
        self.save_session(session)
        return session
    
    def save_session(self, session: Session):
        """Save session to storage with proper error handling"""
        session.last_activity = datetime.utcnow()
        
        if self.enabled:
            try:
                self.redis_client.setex(
                    f"session:{session.session_id}",
                    settings.SESSION_TIMEOUT,
                    json.dumps(session.to_dict())
                )
                logger.debug(f"💾 Saved session to Redis: {session.session_id}")
                return
            except Exception as e:
                logger.error(f"❌ Redis save error: {e}")
                self.enabled = False
        
        # Fallback to memory store
        self.memory_store[session.session_id] = session
        logger.debug(f"💾 Saved session to memory: {session.session_id}")
    
    async def clear_session_context(self, session_id: str):
        """Clear persistent context for a session (thread-safe)"""
        async with self.session_lock(session_id) as session:
            session.clear_persistent_context()
            logger.info(f"🧹 Cleared context for session: {session_id}")
    
    async def delete_session(self, session_id: str):
        """Delete session from storage (thread-safe)"""
        # Acquire lock to ensure no operations are in progress
        lock = await self._get_session_lock(session_id)
        
        async with lock:
            if self.enabled:
                try:
                    self.redis_client.delete(f"session:{session_id}")
                    logger.info(f"🗑️ Deleted session from Redis: {session_id}")
                except Exception as e:
                    logger.error(f"❌ Redis delete error: {e}")
            
            if session_id in self.memory_store:
                del self.memory_store[session_id]
                logger.info(f"🗑️ Deleted session from memory: {session_id}")
        
        # Clean up lock
        async with self._locks_lock:
            if session_id in self._session_locks:
                del self._session_locks[session_id]
    
    def session_exists(self, session_id: str) -> bool:
        """Check if session exists"""
        if self.enabled:
            try:
                return self.redis_client.exists(f"session:{session_id}") > 0
            except Exception as e:
                logger.error(f"❌ Redis exists error: {e}")
                self.enabled = False
        
        return session_id in self.memory_store
    
    def cleanup_expired_sessions(self):
        """Cleanup expired sessions (memory store only)"""
        if not self.enabled:
            now = datetime.utcnow()
            expired = [
                sid for sid, sess in self.memory_store.items()
                if (now - sess.last_activity).total_seconds() > settings.SESSION_TIMEOUT
            ]
            
            for sid in expired:
                del self.memory_store[sid]
                # Also clean up locks
                if sid in self._session_locks:
                    del self._session_locks[sid]
            
            if expired:
                logger.info(f"🧹 Cleaned up {len(expired)} expired sessions")
    
    def get_session_stats(self) -> Dict[str, Any]:
        """Get session statistics"""
        try:
            if self.enabled:
                session_count = len(self.redis_client.keys("session:*"))
                storage_type = "redis"
            else:
                session_count = len(self.memory_store)
                storage_type = "memory"
            
            return {
                "storage_type": storage_type,
                "active_sessions": session_count,
                "processing_sessions": len(self._processing),
                "enabled": self.enabled
            }
        except Exception as e:
            logger.error(f"Error getting session stats: {e}")
            return {
                "storage_type": "unknown",
                "active_sessions": 0,
                "processing_sessions": 0,
                "enabled": False,
                "error": str(e)
            }
    
    def __repr__(self) -> str:
        """String representation"""
        stats = self.get_session_stats()
        return f"SessionService(storage={stats['storage_type']}, sessions={stats['active_sessions']}, processing={stats['processing_sessions']})"