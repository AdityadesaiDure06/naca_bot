from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


from pydantic import BaseModel, Field
from typing import Optional, List, Dict, Any
from datetime import datetime
from enum import Enum


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class ChatMessage(BaseModel):
    role: MessageRole
    content: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: Optional[Dict[str, Any]] = None


class ChatRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=2000)
    session_id: Optional[str] = None
    program_ids: Optional[str] = None  # NEW: "1,2,3" or "1"
    year: Optional[int] = None  # NEW: Can override year from message
    province: Optional[str] = None  # NEW: Can override location from message


class ChatResponse(BaseModel):
    response: str
    session_id: str
    requires_clarification: bool = False
    clarification_options: Optional[List[Dict[str, Any]]] = None
    clarification_count: int = 0
    metadata: Optional[Dict[str, Any]] = None
    timestamp: datetime = Field(default_factory=datetime.utcnow)


class IndicatorMatch(BaseModel):
    indicator_key: int
    indicator_name: str
    program_id: int
    aliases: List[str]
    similarity_score: float


class QueryContext(BaseModel):
    indicators: Optional[List[int]] = None
    locations: Optional[Dict[str, str]] = None
    time_period: Optional[Dict[str, Any]] = None
    aggregation_type: Optional[str] = None
    diseases: Optional[List[str]] = None


class ConversationState(BaseModel):
    pending_clarification: bool = False
    clarification_type: Optional[str] = None
    clarification_options: Optional[List[Dict[str, Any]]] = None
    clarification_count: int = 0
    last_query_context: Optional[QueryContext] = None