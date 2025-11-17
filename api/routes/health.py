from fastapi import APIRouter, Depends
from services.neo4j_service import Neo4jService
from app.dependencies import get_neo4j_service, get_cache_manager
from utils.cache_manager import CacheManager
import logging

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health")
async def health_check(
    neo4j: Neo4jService = Depends(get_neo4j_service),
    cache: CacheManager = Depends(get_cache_manager)
):
    """Health check endpoint"""
    
    status = {
        "status": "healthy",
        "neo4j": "disconnected",
        "redis": "disabled"
    }
    
    # Check Neo4j
    try:
        result = neo4j.execute_query("RETURN 1 as test")
        if result:
            status["neo4j"] = "connected"
    except Exception as e:
        logger.error(f"Neo4j health check failed: {e}")
        status["status"] = "degraded"
    
    # Check Redis
    if cache.enabled:
        status["redis"] = "connected"
    
    return status


@router.get("/stats")
async def get_stats(neo4j: Neo4jService = Depends(get_neo4j_service)):
    """Get database statistics"""
    
    try:
        stats_query = """
        MATCH (i:Indicator)
        WITH count(i) as indicator_count
        MATCH (f:Facility)
        WITH indicator_count, count(f) as facility_count
        MATCH (m:Measurement)
        RETURN indicator_count, facility_count, count(m) as measurement_count
        """
        
        result = neo4j.execute_query(stats_query)
        
        if result:
            return {
                "indicators": result[0]["indicator_count"],
                "facilities": result[0]["facility_count"],
                "measurements": result[0]["measurement_count"]
            }
        
        return {"error": "Unable to fetch stats"}
    
    except Exception as e:
        logger.error(f"Stats query failed: {e}")
        return {"error": str(e)}