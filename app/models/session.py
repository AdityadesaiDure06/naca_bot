from typing import List, Optional, Dict, Any
from datetime import datetime
from app.models.schemas import ChatMessage, ConversationState, QueryContext
import uuid


class Session:
    def __init__(self, session_id: Optional[str] = None):
        self.session_id = session_id or str(uuid.uuid4())
        self.conversation_history: List[ChatMessage] = []
        self.state: ConversationState = ConversationState()
        self.created_at = datetime.utcnow()
        self.last_activity = datetime.utcnow()
        self.metadata: Dict[str, Any] = {}
    
    def add_message(self, message: ChatMessage, max_history: int = 10):
        """Add message and maintain rolling window of last N messages"""
        self.conversation_history.append(message)
        if len(self.conversation_history) > max_history * 2:  # user + assistant pairs
            self.conversation_history = self.conversation_history[-max_history * 2:]
        self.last_activity = datetime.utcnow()
    
    def get_recent_context(self, n: int = 5) -> List[ChatMessage]:
        """Get last N conversation pairs for context"""
        return self.conversation_history[-n * 2:]
    
    def get_last_query_context(self) -> Optional[QueryContext]:
        """Extract context from last successful query"""
        return self.state.last_query_context
    
    def update_state(self, state: ConversationState):
        """Update conversation state"""
        self.state = state
        self.last_activity = datetime.utcnow()
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "conversation_history": [
                {
                    "role": msg.role.value,
                    "content": msg.content,
                    "timestamp": msg.timestamp.isoformat()
                }
                for msg in self.conversation_history
            ],
            "state": self.state.model_dump(),
            "created_at": self.created_at.isoformat(),
            "last_activity": self.last_activity.isoformat(),
            "metadata": self.metadata
        }
    
    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Session":
        session = cls(session_id=data["session_id"])
        session.conversation_history = [
            ChatMessage(
                role=msg["role"],
                content=msg["content"],
                timestamp=datetime.fromisoformat(msg["timestamp"])
            )
            for msg in data["conversation_history"]
        ]
        session.state = ConversationState(**data["state"])
        session.created_at = datetime.fromisoformat(data["created_at"])
        session.last_activity = datetime.fromisoformat(data["last_activity"])
        session.metadata = data.get("metadata", {})
        return session