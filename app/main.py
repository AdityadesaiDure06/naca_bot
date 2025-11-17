from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from api.routes import chat, health
from api.middleware.session_middleware import SessionMiddleware
from app.dependencies import cleanup_services
from config import get_settings
import logging
import sys

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout)
    ]
)

logger = logging.getLogger(__name__)
settings = get_settings()

# Create FastAPI app
app = FastAPI(
    title=settings.APP_NAME,
    description="Healthcare Analytics Chatbot with Neo4j Knowledge Graph",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc"
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Configure appropriately for production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Add session middleware
app.add_middleware(SessionMiddleware)

# Include routers
app.include_router(health.router, tags=["Health"])
app.include_router(chat.router, prefix="", tags=["Chat"])


@app.on_event("startup")
async def startup_event():
    """Application startup"""
    logger.info(f"Starting {settings.APP_NAME}")
    logger.info(f"Debug mode: {settings.DEBUG}")


@app.on_event("shutdown")
async def shutdown_event():
    """Application shutdown"""
    logger.info("Shutting down application")
    cleanup_services()


@app.get("/")
async def root():
    """Root endpoint"""
    return {
        "message": "Healthcare Analytics Chatbot API",
        "version": "1.0.0",
        "docs": "/docs"
    }


# if __name__ == "__main__":
#     import uvicorn
#     uvicorn.run(
#         "app.main:app",
#         host="0.0.0.0",
#         port=5056,
#         reload=settings.DEBUG,
#         log_level="info"
#     )