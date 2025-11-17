from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime


class ChatRequest(BaseModel):
    """Chat request model"""
    message: str
    session_id: Optional[str] = None
    program_ids: Optional[str] = None  # Comma-separated: "1,4,8"
    year: Optional[int] = None
    province: Optional[str] = None


class ChatResponse(BaseModel):
    """Chat response model"""
    response: str
    session_id: str
    requires_clarification: bool = False
    clarification_options: Optional[List[dict]] = None
    clarification_count: int = 0
    metadata: Optional[dict] = None
    timestamp: str = None
    
    class Config:
        json_encoders = {
            datetime: lambda v: v.isoformat()
        }
    
    def __init__(self, **data):
        if 'timestamp' not in data or data['timestamp'] is None:
            data['timestamp'] = datetime.now().isoformat()
        super().__init__(**data)