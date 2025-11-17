#!/usr/bin/env python3
"""
Main entry point for running the Healthcare Analytics Chatbot API.
"""

if __name__ == "__main__":
    import os
    import sys
    
    # Ensure the project root is in the path
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    
    import uvicorn
    from config import get_settings
    
    settings = get_settings()
    
    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=5056,
        reload=settings.DEBUG,
        log_level="info"
    )