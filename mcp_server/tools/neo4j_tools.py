
#neo4jtools
from services.neo4j_service import Neo4jService
from typing import Dict, Any, List, Optional
import logging

logger = logging.getLogger(__name__)


class Neo4jTools:
    """Neo4j database tools with flexible location support"""
    
    def __init__(self, neo4j_service: Neo4jService):
        self.neo4j_service = neo4j_service
    
    def search_indicators(
        self,
        search_term: str,
        year: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None,
        program_ids: Optional[List[int]] = None,
        limit: int = 200
    ) -> List[Dict[str, Any]]:
        """Search for indicators with flexible location filtering"""
        
        # Dynamically extract all location filters
        location_filters = locations or {}

        return self.neo4j_service.search_indicators_with_data_filter(
            search_term=search_term,
            year=year,
            program_ids=program_ids,
            limit=limit,
            **location_filters
        )
    
    def get_indicator_details(self, indicator_key: int) -> Optional[Dict[str, Any]]:
        """Get full indicator details"""
        return self.neo4j_service.get_indicator_by_key(indicator_key)
    
    def get_measurements(
        self,
        indicator_keys: List[int],
        year: Optional[int] = None,
        month: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None,
        limit: int = 1000
    ) -> List[Dict[str, Any]]:
        """Get measurements with flexible location filtering"""
        
        location_filters = locations or {}

        return self.neo4j_service.get_measurements(
            indicator_keys=indicator_keys,
            year=year,
            month=month,
            limit=limit,
            **location_filters
        )
    
    def aggregate_data(
        self,
        indicator_keys: List[int],
        aggregation_level: str = "country",
        year: Optional[int] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        month: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, Any]]:
        """Aggregate measurements with flexible location filtering"""

        location_filters = locations or {}

        # Map user-provided location keys to standard ones
        key_mapping = {
            "state": "province",
            "State": "province",
            "district": "lga",
            "District": "lga",
            "ward": "ward",
            "Ward": "ward",
            "facility": "facility",
            "Facility": "facility",
            "local_government_area":"lga"
        }

        # Normalize location keys
        normalized_filters = {}
        for key, value in location_filters.items():
            normalized_key = key_mapping.get(key, key)
            normalized_filters[normalized_key] = value

        return self.neo4j_service.aggregate_measurements(
            indicator_keys=indicator_keys,
            aggregation_level=aggregation_level,
            year=year,
            start_year=start_year,
            end_year=end_year,
            month=month,
            **normalized_filters
        )

    def get_time_series(
        self,
        indicator_keys: List[int],
        group_by: str = "month",
        year: Optional[int] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        Locations: Optional[Dict[str, str]] = None
    ) -> List[Dict[str, Any]]:
        """Get time series data with flexible location filtering"""
        

        return self.neo4j_service.get_time_series(
            indicator_keys=indicator_keys,
            group_by=group_by,
            year=year,
            start_year=start_year,
            end_year=end_year,
            Locations=  Locations
        )
    
    def get_all_locations(self, level: str = "province") -> List[str]:
        """Get all locations at specified level"""
        level_map = {
            "country": "country",
            "state": "province",
            "province": "province",
            "lga": "lga",
            "district": "lga",
            "ward": "ward",
            "facility": "facility"
        }
        
        neo4j_level = level_map.get(level.lower(), "province")
        return self.neo4j_service.get_all_locations(neo4j_level)
    
    def get_program_info(self, program_ids: List[int]) -> List[Dict[str, Any]]:
        """Get program information"""
        return self.neo4j_service.get_program_info(program_ids)
