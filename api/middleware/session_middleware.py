from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response
import uuid
import logging

logger = logging.getLogger(__name__)


class SessionMiddleware(BaseHTTPMiddleware):
    """Middleware to handle session creation and validation"""
    
    async def dispatch(self, request: Request, call_next):
        # Skip session for health checks
        if request.url.path == "/health":
            return await call_next(request)
        
        # Extract or create session ID
        session_id = request.headers.get("X-Session-ID")
        
        if not session_id:
            session_id = str(uuid.uuid4())
            logger.info(f"Generated new session ID: {session_id}")
        
        # Attach session ID to request state
        request.state.session_id = session_id
        
        # Process request
        response = await call_next(request)
        
        # Add session ID to response headers
        response.headers["X-Session-ID"] = session_id
        
        return response