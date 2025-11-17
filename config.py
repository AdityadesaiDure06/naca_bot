from pydantic_settings import BaseSettings
from functools import lru_cache


class Settings(BaseSettings):
    # Neo4j Configuration
    NEO4J_URI: str = "bolt://localhost:7687"
    NEO4J_USER: str = "neo4j"
    NEO4J_PASSWORD: str = "password"
    NEO4J_DATABASE: str = "neo4j"
    
    # Groq Configuration
    GROQ_API_KEY: str
    GROQ_MODEL: str = "llama-3.3-70b-versatile"
    GROQ_TEMPERATURE: float = 0.1
    GROQ_MAX_TOKENS: int = 2000
    
    # Redis Configuration
    REDIS_HOST: str = "localhost"
    REDIS_PORT: int = 6379
    REDIS_DB: int = 0
    REDIS_PASSWORD: str | None = None
    
    # Application Configuration
    APP_NAME: str = "Healthcare Analytics Chatbot"
    DEBUG: bool = False
    SESSION_TIMEOUT: int = 3600  # 1 hour
    MAX_CONVERSATION_HISTORY: int = 10
    MAX_CLARIFICATION_ATTEMPTS: int = 3
    SIMILARITY_THRESHOLD: float = 0.75
    
    # MCP Configuration
    MCP_SERVER_NAME: str = "healthcare-mcp"
    MCP_SERVER_VERSION: str = "1.0.0"
    
    # Query Configuration
    QUERY_TIMEOUT: int = 30  # seconds
    MAX_RESULTS: int = 1000
    CACHE_TTL: int = 300  # 5 minutes
    
    class Config:
        env_file = ".env"
        case_sensitive = True


@lru_cache()
def get_settings() -> Settings:
    return Settings()