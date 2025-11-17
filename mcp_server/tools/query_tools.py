from typing import Dict, Any, List, Optional
from mcp_server.tools.neo4j_tools import Neo4jTools
import logging
import time

logger = logging.getLogger(__name__)


class QueryTools:
    """Query execution tools"""
    
    def __init__(self, neo4j_tools: Neo4jTools):
        self.neo4j_tools = neo4j_tools
    
    def execute_query(
        self,
        indicator_keys: List[int],
        locations: Optional[Dict[str, str]] = None,
        time_period: Optional[Dict[str, Any]] = None,
        aggregation: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Execute query with flexible location support
        
        locations can contain:
        - country: "Nigeria"
        - province: "Lagos"
        - lga: "Ikeja"
        - ward: "Ward 5"
        - facility: "General Hospital"
        """
        
        if not indicator_keys:
            logger.warning("No indicator keys provided")
            return []
        
        logger.info(f"🔍 Executing query: indicators={indicator_keys}")
        logger.info(f"📍 Locations: {locations}")
        logger.info(f"📅 Time: {time_period}")
        logger.info(f"📊 Aggregation: {aggregation}")
        
        # Determine aggregation level from locations
        aggregation_level = self._determine_aggregation_level(locations)
        
        # Extract time parameters
        year = time_period.get("year") if time_period else None
        start_year = time_period.get("start_year") if time_period else None
        end_year = time_period.get("end_year") if time_period else None
        month = time_period.get("month") if time_period else None
        
        # Handle time series
        if aggregation == "time_series":
            logger.info(f"📈 Executing time series query")
            return self.neo4j_tools.get_time_series(
                indicator_keys=indicator_keys,
                group_by="month",
                year=year,
                start_year=start_year,
                end_year=end_year,
                Locations=locations  # Pass full dict
            )
        
        # Handle comparison
        elif aggregation == "comparison":
            logger.info(f"⚖️ Executing comparison query at level: {aggregation_level}")
            return self.neo4j_tools.aggregate_data(
                indicator_keys=indicator_keys,
                aggregation_level=aggregation_level,
                year=year,
                start_year=start_year,
                end_year=end_year,
                month=month,
                locations=locations  # Pass full dict
            )
        
        # Handle aggregation
        else:
            logger.info(f"📊 Executing aggregation at level: {aggregation_level}")
            return self.neo4j_tools.aggregate_data(
                indicator_keys=indicator_keys,
                aggregation_level=aggregation_level,
                year=year,
                start_year=start_year,
                end_year=end_year,
                month=month,
                locations=locations  # Pass full dict
            )
    def _determine_aggregation_level(self, locations: Optional[Dict[str, str]]) -> str:
        """
        Determine aggregation level from locations dict
        
        HIERARCHY (most specific first):
        facility > ward > lga > province > country
        """
        
        if not locations:
            return "country"
        
        # Return most specific level available
        if locations.get("facility"):
            return "facility"
        elif locations.get("ward"):
            return "ward"
        elif locations.get("lga"):
            return "lga"
        elif locations.get("province"):
            return "province"
        else:
            return "country"