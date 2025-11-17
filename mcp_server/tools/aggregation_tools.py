from typing import Dict, Any, List, Optional
from services.neo4j_service import Neo4jService
import logging

logger = logging.getLogger(__name__)


class AggregationTools:
    """Tools for data aggregation operations"""
    
    def __init__(self, neo4j_service: Neo4jService):
        self.neo4j = neo4j_service
    
    def aggregate_by_time(
        self,
        indicator_keys: List[int],
        time_unit: str = "month",
        year: Optional[int] = None,
        province: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Aggregate measurements by time period"""
        
        where_clauses = ["i.indicator_key IN $indicator_keys"]
        params = {"indicator_keys": indicator_keys}
        
        if year:
            where_clauses.append("m.year = $year")
            params["year"] = year
        
        if province:
            where_clauses.append("p.name = $province")
            params["province"] = province
        
        where_clause = " AND ".join(where_clauses)
        
        time_field_map = {
            "month": "m.month",
            "quarter": "m.quarter",
            "year": "m.year"
        }
        
        time_field = time_field_map.get(time_unit, "m.month")
        
        query = f"""
        MATCH (c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->()-[:HAS_WARD]->()
              -[:HAS_FACILITY]->(f:Facility)-[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
        WHERE {where_clause}
        RETURN {time_field} as time_period,
               m.year as year,
               i.indicator_key as indicator_key,
               i.indicator_name as indicator_name,
               count(m) as measurement_count,
               sum(m.indicator_value) as total_value,
               avg(m.indicator_value) as avg_value,
               min(m.indicator_value) as min_value,
               max(m.indicator_value) as max_value,
               stdDev(m.indicator_value) as std_dev
        ORDER BY m.year, time_period
        """
        
        return self.neo4j.execute_query(query, params)
    
    def aggregate_by_location(
        self,
        indicator_keys: List[int],
        location_level: str = "province",
        year: Optional[int] = None,
        month: Optional[int] = None,
        parent_location: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Aggregate measurements by geographic location"""
        
        level_map = {
            "country": {
                "node": "c:Country",
                "field": "c.name",
                "path": "(c:Country)-[:HAS_PROVINCE]->()-[:HAS_LGA]->()-[:HAS_WARD]->()-[:HAS_FACILITY]->(f:Facility)"
            },
            "province": {
                "node": "p:Province",
                "field": "p.name",
                "path": "(c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->()-[:HAS_WARD]->()-[:HAS_FACILITY]->(f:Facility)"
            },
            "lga": {
                "node": "l:LGA",
                "field": "l.name",
                "path": "(c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->(l:LGA)-[:HAS_WARD]->()-[:HAS_FACILITY]->(f:Facility)"
            },
            "ward": {
                "node": "w:Ward",
                "field": "w.name",
                "path": "(c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->(l:LGA)-[:HAS_WARD]->(w:Ward)-[:HAS_FACILITY]->(f:Facility)"
            },
            "facility": {
                "node": "f:Facility",
                "field": "f.facility_name",
                "path": "(c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->(l:LGA)-[:HAS_WARD]->(w:Ward)-[:HAS_FACILITY]->(f:Facility)"
            }
        }
        
        if location_level not in level_map:
            location_level = "province"
        
        config = level_map[location_level]
        match_pattern = config["path"]
        group_field = config["field"]
        
        where_clauses = ["i.indicator_key IN $indicator_keys"]
        params = {"indicator_keys": indicator_keys}
        
        if year:
            where_clauses.append("m.year = $year")
            params["year"] = year
        
        if month:
            where_clauses.append("m.month = $month")
            params["month"] = month
        
        if parent_location:
            if location_level == "province":
                where_clauses.append("c.name = $parent_location")
            elif location_level == "lga":
                where_clauses.append("p.name = $parent_location")
            elif location_level == "ward":
                where_clauses.append("l.name = $parent_location")
            elif location_level == "facility":
                where_clauses.append("w.name = $parent_location")
            params["parent_location"] = parent_location
        
        where_clause = " AND ".join(where_clauses)
        
        query = f"""
        MATCH {match_pattern}-[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
        WHERE {where_clause}
        RETURN {group_field} as location,
               i.indicator_key as indicator_key,
               i.indicator_name as indicator_name,
               count(m) as measurement_count,
               sum(m.indicator_value) as total_value,
               avg(m.indicator_value) as avg_value,
               min(m.indicator_value) as min_value,
               max(m.indicator_value) as max_value,
               stdDev(m.indicator_value) as std_dev
        ORDER BY total_value DESC
        LIMIT 100
        """
        
        return self.neo4j.execute_query(query, params)
    
    def compare_locations(
        self,
        indicator_keys: List[int],
        location_level: str,
        locations: List[str],
        year: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Compare specific locations"""
        
        level_field_map = {
            "province": "p.name",
            "lga": "l.name",
            "ward": "w.name",
            "facility": "f.facility_name"
        }
        
        location_field = level_field_map.get(location_level, "p.name")
        
        where_clauses = [
            "i.indicator_key IN $indicator_keys",
            f"{location_field} IN $locations"
        ]
        params = {
            "indicator_keys": indicator_keys,
            "locations": locations
        }
        
        if year:
            where_clauses.append("m.year = $year")
            params["year"] = year
        
        where_clause = " AND ".join(where_clauses)
        
        query = f"""
        MATCH (c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->(l:LGA)
              -[:HAS_WARD]->(w:Ward)-[:HAS_FACILITY]->(f:Facility)
              -[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
        WHERE {where_clause}
        RETURN {location_field} as location,
               i.indicator_name as indicator_name,
               count(m) as measurement_count,
               sum(m.indicator_value) as total_value,
               avg(m.indicator_value) as avg_value
        ORDER BY location, indicator_name
        """
        
        return self.neo4j.execute_query(query, params)
    
    def get_top_performers(
        self,
        indicator_keys: List[int],
        location_level: str = "province",
        year: Optional[int] = None,
        limit: int = 10,
        order: str = "DESC"
    ) -> List[Dict[str, Any]]:
        """Get top/bottom performing locations"""
        
        results = self.aggregate_by_location(
            indicator_keys=indicator_keys,
            location_level=location_level,
            year=year
        )
        
        # Sort results
        reverse = (order.upper() == "DESC")
        sorted_results = sorted(
            results,
            key=lambda x: x.get("avg_value", 0),
            reverse=reverse
        )
        
        return sorted_results[:limit]
    
    def get_trends(
        self,
        indicator_keys: List[int],
        start_year: int,
        end_year: int,
        province: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Get trends over multiple years"""
        
        where_clauses = [
            "i.indicator_key IN $indicator_keys",
            "m.year >= $start_year",
            "m.year <= $end_year"
        ]
        params = {
            "indicator_keys": indicator_keys,
            "start_year": start_year,
            "end_year": end_year
        }
        
        if province:
            where_clauses.append("p.name = $province")
            params["province"] = province
        
        where_clause = " AND ".join(where_clauses)
        
        query = f"""
        MATCH (c:Country)-[:HAS_PROVINCE]->(p:Province)-[:HAS_LGA]->()-[:HAS_WARD]->()
              -[:HAS_FACILITY]->(f:Facility)-[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
        WHERE {where_clause}
        RETURN m.year as year,
               m.quarter as quarter,
               i.indicator_name as indicator_name,
               count(m) as measurement_count,
               sum(m.indicator_value) as total_value,
               avg(m.indicator_value) as avg_value
        ORDER BY m.year, m.quarter
        """
        
        return self.neo4j.execute_query(query, params)
    
    def calculate_growth_rate(
        self,
        indicator_keys: List[int],
        base_year: int,
        compare_year: int,
        location_level: str = "province"
    ) -> List[Dict[str, Any]]:
        """Calculate growth rate between two years"""
        
        # Get base year data
        base_data = self.aggregate_by_location(
            indicator_keys=indicator_keys,
            location_level=location_level,
            year=base_year
        )
        
        # Get compare year data
        compare_data = self.aggregate_by_location(
            indicator_keys=indicator_keys,
            location_level=location_level,
            year=compare_year
        )
        
        # Create lookup dictionaries
        base_lookup = {
            (d["location"], d["indicator_key"]): d["avg_value"]
            for d in base_data
        }
        
        # Calculate growth rates
        results = []
        for compare_record in compare_data:
            location = compare_record["location"]
            indicator_key = compare_record["indicator_key"]
            compare_value = compare_record["avg_value"]
            
            key = (location, indicator_key)
            if key in base_lookup:
                base_value = base_lookup[key]
                
                if base_value > 0:
                    growth_rate = ((compare_value - base_value) / base_value) * 100
                else:
                    growth_rate = None
                
                results.append({
                    "location": location,
                    "indicator_name": compare_record["indicator_name"],
                    "base_year": base_year,
                    "base_value": base_value,
                    "compare_year": compare_year,
                    "compare_value": compare_value,
                    "growth_rate_percent": growth_rate,
                    "absolute_change": compare_value - base_value
                })
        
        # Sort by growth rate
        results.sort(key=lambda x: x["growth_rate_percent"] or 0, reverse=True)
        
        return results
    
    def get_percentile_rankings(
        self,
        indicator_keys: List[int],
        location_level: str = "province",
        year: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Get percentile rankings for locations"""
        
        data = self.aggregate_by_location(
            indicator_keys=indicator_keys,
            location_level=location_level,
            year=year
        )
        
        # Sort by avg_value
        sorted_data = sorted(data, key=lambda x: x.get("avg_value", 0))
        
        total = len(sorted_data)
        
        # Calculate percentiles
        results = []
        for rank, record in enumerate(sorted_data, start=1):
            percentile = (rank / total) * 100
            
            results.append({
                **record,
                "rank": rank,
                "percentile": percentile,
                "total_locations": total
            })
        
        return results