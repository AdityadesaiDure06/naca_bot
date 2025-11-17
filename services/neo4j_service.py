from neo4j import GraphDatabase, Session as Neo4jSession
from typing import List, Dict, Any, Optional
import logging
from contextlib import contextmanager
from config import get_settings
import time
logger = logging.getLogger(__name__)
settings = get_settings()
import json

class Neo4jService:
    def __init__(self):
        self.driver = GraphDatabase.driver(
            settings.NEO4J_URI,
            auth=(settings.NEO4J_USER, settings.NEO4J_PASSWORD),
            max_connection_lifetime=3600,
            max_connection_pool_size=50,
            connection_acquisition_timeout=30
        )
    
    @contextmanager
    def get_session(self) -> Neo4jSession:
        session = self.driver.session(database=settings.NEO4J_DATABASE)
        try:
            yield session
        finally:
            session.close()
        
    def execute_query(
        self,
        query: str,
        parameters: Dict[str, Any] = None,
        timeout: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        """Execute a Cypher query and return results"""
        try:
            with self.get_session() as session:
                if timeout:
                    result = session.run(query, parameters or {}, timeout=timeout)
                else:
                    result = session.run(query, parameters or {})
                
                return [dict(record) for record in result]
        except Exception as e:
            logger.error(f"Query execution failed: {e}")
            raise
        
    def search_indicators_fulltext(self, search_term: str, limit: int = 20) -> List[Dict[str, Any]]:
        """Full-text search on indicators"""
        query = """
        CALL db.index.fulltext.queryNodes('indicator_search_idx', $search_term) 
        YIELD node, score
        WHERE EXISTS {
            MATCH (node)<-[:MEASURES]-(:Measurement)
        }
        RETURN node.indicator_key AS indicator_key,
            node.indicator_name AS indicator_name,
            node.program_id AS program_id,
            node.aliases AS aliases,
            score
        ORDER BY score DESC
        LIMIT $limit
        """
        return self.execute_query(query, {"search_term": search_term, "limit": limit})
    
    def get_indicator_by_key(self, indicator_key: int) -> Optional[Dict[str, Any]]:
        """Get indicator details by key"""
        query = """
        MATCH (i:Indicator {indicator_key: $indicator_key})
        RETURN i.indicator_key as indicator_key,
               i.indicator_name as indicator_name,
               i.program_id as program_id,
               i.aliases as aliases
        """
        results = self.execute_query(query, {"indicator_key": indicator_key})
        return results[0] if results else None
    
    def get_measurements(
        self,
        indicator_keys: List[int],
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        year: Optional[int] = None,
        month: Optional[int] = None,
        quarter: Optional[int] = None,
        country: Optional[str] = None,
        province: Optional[str] = None,
        lga: Optional[str] = None,
        ward: Optional[str] = None,
        facility: Optional[str] = None,
        limit: int = 1000,
        group_by_year: bool = True
    ) -> List[Dict[str, Any]]:
        """Get measurements with flexible location filtering and year-based grouping"""
            
        def ensure_list(value):
            if value is None:
                return None
            if isinstance(value, list):
                return value
            return [value]
        
        # Build location path
        location_match = "(c:Country)"
        location_where = []
        
        if country:
            country_list = ensure_list(country)
            if len(country_list) == 1:
                location_where.append("c.name = $country")
            else:
                location_where.append("c.name IN $country")
        
        if province:
            location_match += "-[:HAS_PROVINCE]->(p:Province)"
            province_list = ensure_list(province)
            if len(province_list) == 1:
                location_where.append("p.name = $province")
            else:
                location_where.append("p.name IN $province")
        
        if lga:
            location_match += "-[:HAS_LGA]->(l:LGA)"
            lga_list = ensure_list(lga)

        if ward:
            location_match += "-[:HAS_WARD]->(w:Ward)"
            ward_list = ensure_list(ward)
            if len(ward_list) == 1:
                location_where.append("w.name = $ward")
            else:
                location_where.append("w.name IN $ward")
        location_match += "-[:HAS_FACILITY]->(f:Facility)"

        if len(lga_list) == 1:
            location_where.append("l.name = $lga")
        else:
            location_where.append("l.name IN $lga")
        
        if ward:
            location_match += "-[:HAS_WARD]->(w:Ward)"
            location_where.append("w.name = $ward")
        
        location_match += "-[:HAS_FACILITY]->(f:Facility)"
        
        if facility:
            facility_list = ensure_list(facility)
            if len(facility_list) == 1:
                location_where.append("f.facility_name = $facility")
            else:
                location_where.append("f.facility_name IN $facility")
        
        # Build time filters
        time_where = []
        if year:
            year_list = ensure_list(year)
            if len(year_list) == 1:
                time_where.append("m.year = $year")
            else:
                time_where.append("m.year IN $year")
        
        if month:
            month_list = ensure_list(month)
            if len(month_list) == 1:
                time_where.append("m.month = $month")
            else:
                time_where.append("m.month IN $month")
        
        if quarter:
            quarter_list = ensure_list(quarter)
            if len(quarter_list) == 1:
                time_where.append("m.quarter = $quarter")
            else:
                time_where.append("m.quarter IN $quarter")
        
        if start_date:
            time_where.append("m.indicator_txn_date >= date($start_date)")
        if end_date:
            time_where.append("m.indicator_txn_date <= date($end_date)")
        
        # Combine all WHERE clauses
        where_clauses = []
        where_clauses.append("i.indicator_key IN $indicator_keys")
        where_clauses.extend(location_where)
        where_clauses.extend(time_where)
        
        where_clause = " AND ".join(where_clauses) if where_clauses else "true"
        
        # Add grouping if requested
        if group_by_year and not year:  # Only group if specific year not requested
            query = f"""
            MATCH {location_match}-[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
            WHERE {where_clause}
            WITH m.year as year,
                 i.indicator_key as indicator_key,
                 i.indicator_name as indicator_name,
                 count(m) as measurement_count,
                 sum(m.indicator_value) as total_value,
                 avg(m.indicator_value) as avg_value
            RETURN year,
                   indicator_key,
                   indicator_name,
                   measurement_count,
                   total_value,
                   avg_value
            ORDER BY year DESC
            LIMIT $limit
            """
        else:
            query = f"""
            MATCH {location_match}-[:REPORTED]->(m:Measurement)-[:MEASURES]->(i:Indicator)
            WHERE {where_clause}
            RETURN i.indicator_key as indicator_key,
                   i.indicator_name as indicator_name,
                   m.indicator_value as value,
                   m.indicator_txn_date as date,
                   m.year as year,
                   m.month as month,
                   m.quarter as quarter,
                   m.aggregation_type as aggregation_type,
                   f.facility_name as facility,
                   COALESCE(w.name, '') as ward,
                   COALESCE(l.name, '') as lga,
                   COALESCE(p.name, '') as province,
                   c.name as country
            ORDER BY m.indicator_txn_date DESC
            LIMIT $limit
            """
        
        params = {
            "indicator_keys": indicator_keys,
            "limit": limit,
            "country": ensure_list(country) if country else None,
            "province": ensure_list(province) if province else None,
            "lga": ensure_list(lga) if lga else None,
            "ward": ensure_list(ward) if ward else None,
            "facility": ensure_list(facility) if facility else None,
            "year": ensure_list(year) if year else None,
            "month": ensure_list(month) if month else None,
            "quarter": ensure_list(quarter) if quarter else None,
            "start_date": start_date,
            "end_date": end_date
        }
    
        
        return self.execute_query(query, params)
    
    def aggregate_measurements(
        self,
        indicator_keys: List[int],
        aggregation_level: str,
        year: Optional[int] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        month: Optional[int] = None,
        quarter: Optional[int] = None,
        country: Optional[str] = None,
        province: Optional[str] = None,
        lga: Optional[str] = None,
        ward: Optional[str] = None,
        facility: Optional[str] = None,
        group_by_year: bool = True,
        group_by_location: bool = False
    ) -> List[Dict[str, Any]]:
        """
        Aggregate measurements with year-based grouping by default
        Supports both location and time-based grouping
        """
        logger.info(f"📊 aggregate_measurements called with indicator_keys: {indicator_keys} (type: {type(indicator_keys)})")
        
        # Validate indicator_keys is flat list
        if indicator_keys and isinstance(indicator_keys[0], list):
            logger.error(f"❌ NESTED LIST DETECTED: {indicator_keys}")
            # Flatten it
            flat_keys = []
            for item in indicator_keys:
                if isinstance(item, list):
                    flat_keys.extend(item)
                else:
                    flat_keys.append(item)
            indicator_keys = flat_keys
            logger.info(f"🔧 Flattened to: {indicator_keys}")        
        logger.info(f"📊 Aggregating: level={aggregation_level}, year={year}, group_by_year={group_by_year}, group_by_location={group_by_location}")
        
        """
        Aggregate measurements with year-based grouping by default
        Supports both location and time-based grouping
        """
        
        logger.info(f"📊 Aggregating: level={aggregation_level}, year={year}, group_by_year={group_by_year}, group_by_location={group_by_location}")
        
        # Determine if we should group by year
        should_group_by_year = group_by_year and not year  # Don't group if specific year requested
        def ensure_list(value):
            """Convert single values to list, keep lists as-is"""
            if value is None:
                return None
            if isinstance(value, list):
                return value
            return [value]        
        # If no specific year but range given, group by year
        if start_year and end_year:
            should_group_by_year = True
        
        level_map = {
            "country": ("c:Country", "c.name"),
            "province": ("p:Province", "p.name"),
            "lga": ("l:LGA", "l.name"),
            "ward": ("w:Ward", "w.name"),
            "facility": ("f:Facility", "f.facility_name")
        }
        
        if aggregation_level not in level_map:
            aggregation_level = "country"
        
        node_pattern, group_field = level_map[aggregation_level]
        
        # Build match pattern
        location_match = """
        MATCH (f:Facility)-[:REPORTED]->(m)
        MATCH (w:Ward)-[:HAS_FACILITY]->(f)
        MATCH (l:LGA)-[:HAS_WARD]->(w)
        MATCH (p:Province)-[:HAS_LGA]->(l)
        MATCH (c:Country)-[:HAS_PROVINCE]->(p)
        """
        
        # Build WHERE clauses
        where_clauses = [
            "i.indicator_key IN $indicator_keys",
            "m.indicator_value IS NOT NULL"
        ]
        params = {"indicator_keys": indicator_keys}
        
        # Time filters
        if start_year and end_year:
            where_clauses.append("m.year >= $start_year AND m.year <= $end_year")
            params["start_year"] = start_year
            params["end_year"] = end_year
        elif year:
            year_list = ensure_list(year)
            if len(year_list) == 1:
                where_clauses.append("m.year = $year")
                params["year"] = year_list[0]
            else:
                where_clauses.append("m.year IN $years")
                params["years"] = year_list
        
        if month:
            month_list = ensure_list(month)
            if len(month_list) == 1:
                where_clauses.append("m.month = $month")
                params["month"] = month_list[0]
            else:
                where_clauses.append("m.month IN $months")
                params["months"] = month_list
    
        if quarter:
            quarter_list = ensure_list(quarter)
            if len(quarter_list) == 1:
                where_clauses.append("m.quarter = $quarter")
                params["quarter"] = quarter_list[0]
            else:
                where_clauses.append("m.quarter IN $quarters")
                params["quarters"] = quarter_list
        
        # ✅ Location filters - HANDLE BOTH SINGLE AND LISTS
        location_where = []

    
        if country:
            country_list = ensure_list(country)
            if len(country_list) == 1:
                location_where.append("c.name = $country")
                params["country"] = country_list[0]
            else:
                location_where.append("c.name IN $countries")
                params["countries"] = country_list
        
        if province:
            province_list = ensure_list(province)
            if len(province_list) == 1:
                location_where.append("p.name = $province")
                params["province"] = province_list[0]
            else:
                location_where.append("p.name IN $provinces")
                params["provinces"] = province_list
        
        if lga:
            lga_list = ensure_list(lga)
            if len(lga_list) == 1:
                location_where.append("l.name = $lga")
                params["lga"] = lga_list[0]
            else:
                location_where.append("l.name IN $lgas")
                params["lgas"] = lga_list
        
        if ward:
            ward_list = ensure_list(ward)
            if len(ward_list) == 1:
                location_where.append("w.name = $ward")
                params["ward"] = ward_list[0]
            else:
                location_where.append("w.name IN $wards")
                params["wards"] = ward_list
        

        if facility:
            facility_list = ensure_list(facility)
            if len(facility_list) == 1:
                location_where.append("f.facility_name = $facility")
                params["facility"] = facility_list[0]
            else:
                location_where.append("f.facility_name IN $facilities")
                params["facilities"] = facility_list
        
        measurement_where = " AND ".join(where_clauses)
        location_where_clause = " AND ".join(location_where) if location_where else "true"
        
        # Build query
        if group_by_location or should_group_by_year:
            # Build WITH clause with proper aliases
            with_fields = []
            if group_by_location:
                with_fields.append(f"{group_field} as location")
            if should_group_by_year:
                with_fields.append("m.year as year")
            with_fields.append("i.indicator_name as indicator_name")
            with_fields.append("collect(m.indicator_value) as values")
            
            with_clause = ", ".join(with_fields)
            
            # Build RETURN clause
            return_parts = []
            if group_by_location:
                return_parts.append("location")
            if should_group_by_year:
                return_parts.append("year")
            return_parts.append("indicator_name")
            
            return_prefix = ", ".join(return_parts)
            
            query = f"""
            MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
            WHERE {measurement_where}
            {location_match}
            WHERE {location_where_clause}
            WITH {with_clause}
            RETURN {return_prefix},
                size(values) as measurement_count,
                reduce(s = 0.0, x IN values | s + x) as total_value,
                reduce(s = 0.0, x IN values | s + x) / size(values) as avg_value,
                reduce(min = values[0], x IN values | CASE WHEN x < min THEN x ELSE min END) as min_value,
                reduce(max = values[0], x IN values | CASE WHEN x > max THEN x ELSE max END) as max_value
            ORDER BY {('year DESC, ' if should_group_by_year else '') + 'total_value DESC'}
            LIMIT 1000
            """
        else:
            query = f"""
            MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
            WHERE {measurement_where}
            {location_match}
            WHERE {location_where_clause}
            WITH {group_field} as location,
                i.indicator_name as indicator_name,
                collect(m.indicator_value) as values
            RETURN location,
                indicator_name,
                size(values) as measurement_count,
                reduce(s = 0.0, x IN values | s + x) as total_value,
                reduce(s = 0.0, x IN values | s + x) / size(values) as avg_value,
                reduce(min = values[0], x IN values | CASE WHEN x < min THEN x ELSE min END) as min_value,
                reduce(max = values[0], x IN values | CASE WHEN x > max THEN x ELSE max END) as max_value
            ORDER BY total_value DESC
            LIMIT 1000
            """
        
        try:
            return self.execute_query(query, params)
        except Exception as e:
            logger.error(f"❌ Aggregation query failed: {e}")
            return []
        
    def get_time_series(
        self,
        indicator_keys: List[int],
        group_by: str = "year",
        year: Optional[int] = None,
        start_year: Optional[int] = None,
        end_year: Optional[int] = None,
        group_by_location: Optional[str] = None,
        **location_filters
    ) -> List[Dict[str, Any]]:
        """
        Get time series data with fully dynamic location support
        
        Args:
            indicator_keys: List of indicator keys to query
            group_by: Time grouping ('year', 'month', 'quarter') - defaults to 'year'
            year: Specific year to filter (can be int or list)
            start_year: Start year for range
            end_year: End year for range
            group_by_location: Location level to group by ('country', 'province', 'lga', 'ward', 'facility')
            **location_filters: Dynamic location filters (country=, province=, lga=, ward=, facility=)
        
        Returns:
            List of time series data points with optional location grouping
        """
        
        # ✅ Helper function to normalize to list
        def ensure_list(value):
            """Convert single values to list, keep lists as-is, handle None"""
            if value is None:
                return None
            if isinstance(value, list):
                return value
            return [value]
        
        # Auto-determine time grouping level
        if group_by not in ["year", "month", "quarter"]:
            group_by = "year"
        
        # If specific year given but no explicit group_by, use month
        if year and group_by == "year":
            group_by = "month"
        
        # ✅ CRITICAL: Start with indicator_keys filter
        where_clauses = ["i.indicator_key IN $indicator_keys"]
        params = {"indicator_keys": indicator_keys}
        
        # ✅ Time filters - HANDLE BOTH SINGLE AND LISTS
        if start_year and end_year:
            where_clauses.append("m.year >= $start_year AND m.year <= $end_year")
            params["start_year"] = start_year
            params["end_year"] = end_year
            logger.info(f"📈 Time series for years {start_year}-{end_year}")
        elif year:
            year_list = ensure_list(year)
            if len(year_list) == 1:
                where_clauses.append("m.year = $year")
                params["year"] = year_list[0]
                logger.info(f"📈 Time series for year {year_list[0]}")
            else:
                where_clauses.append("m.year IN $years")
                params["years"] = year_list
                logger.info(f"📈 Time series for years {year_list}")
        
        # ✅ DYNAMIC Location filters - HANDLE BOTH SINGLE AND LISTS
        location_where = []
        
        # Extract location filters from kwargs
        country = location_filters.get('country')
        province = location_filters.get('province')
        lga = location_filters.get('lga')
        ward = location_filters.get('ward')
        facility = location_filters.get('facility')
        
        if country:
            country_list = ensure_list(country)
            if len(country_list) == 1:
                location_where.append("c.name = $country")
                params["country"] = country_list[0]
            else:
                location_where.append("c.name IN $countries")
                params["countries"] = country_list
        
        if province:
            province_list = ensure_list(province)
            if len(province_list) == 1:
                location_where.append("p.name = $province")
                params["province"] = province_list[0]
            else:
                location_where.append("p.name IN $provinces")
                params["provinces"] = province_list
        
        if lga:
            lga_list = ensure_list(lga)
            if len(lga_list) == 1:
                location_where.append("l.name = $lga")
                params["lga"] = lga_list[0]
            else:
                location_where.append("l.name IN $lgas")
                params["lgas"] = lga_list
        
        if ward:
            ward_list = ensure_list(ward)
            if len(ward_list) == 1:
                location_where.append("w.name = $ward")
                params["ward"] = ward_list[0]
            else:
                location_where.append("w.name IN $wards")
                params["wards"] = ward_list
        
        if facility:
            facility_list = ensure_list(facility)
            if len(facility_list) == 1:
                location_where.append("f.facility_name = $facility")
                params["facility"] = facility_list[0]
            else:
                location_where.append("f.facility_name IN $facilities")
                params["facilities"] = facility_list
        
        # Combine all WHERE clauses
        where_clause = " AND ".join(where_clauses)
        location_where_clause = " AND ".join(location_where) if location_where else "true"
        
        # Time grouping field
        group_field = f"m.{group_by}"
        
        # ✅ DYNAMIC Location grouping
        location_field = ""
        location_return = ""
        
        if group_by_location:
            location_map = {
                "country": ("c.name", "country"),
                "province": ("p.name", "province"),
                "lga": ("l.name", "lga"),
                "ward": ("w.name", "ward"),
                "facility": ("f.facility_name", "facility")
            }
            
            if group_by_location.lower() in location_map:
                field, alias = location_map[group_by_location.lower()]
                location_field = f", {field}"
                location_return = f"{field} AS location_name, '{group_by_location}' AS location_level,"
                logger.info(f"📍 Grouping by location: {group_by_location}")
        
        # ✅ Build final query
        query = f"""
        MATCH (i:Indicator)<-[:MEASURES]-(m:Measurement)
            <-[:REPORTED]-(f:Facility)
            <-[:HAS_FACILITY]-(w:Ward)
            <-[:HAS_WARD]-(l:LGA)
            <-[:HAS_LGA]-(p:Province)
            <-[:HAS_PROVINCE]-(c:Country)
        WHERE {where_clause}
        AND {location_where_clause}
        WITH {group_field} AS time_period,
            m.year AS year,
            i.indicator_name AS indicator_name
            {location_field},
            m.indicator_value AS value
        RETURN time_period,
            year,
            {location_return}
            indicator_name,
            COUNT(value) AS measurement_count,
            SUM(value) AS total_value,
            AVG(value) AS avg_value,
            MIN(value) AS min_value,
            MAX(value) AS max_value
        ORDER BY year, time_period{', location_name' if location_field else ''}
        """

        logger.info(f"📈 Time series: group_by={group_by}, location_level={group_by_location}, filters={location_filters}")
        
        # ✅ Log query for debugging
        logger.debug(f"🔍 Time series query: {query}")
        logger.debug(f"🔍 Parameters: {params}")
        
        return self.execute_query(query, params)       
    def get_location_hierarchy(self, facility_name: str) -> Optional[Dict[str, Any]]:
        """Get full location hierarchy for a facility"""
        query = """
        MATCH path = (c:Country)-[:HAS_PROVINCE]->(p:Province)
                    -[:HAS_LGA]->(l:LGA)-[:HAS_WARD]->(w:Ward)
                    -[:HAS_FACILITY]->(f:Facility {facility_name: $facility_name})
        RETURN c.name as country,
               p.name as province,
               l.name as lga,
               w.name as ward,
               f.facility_name as facility
        LIMIT 1
        """
        results = self.execute_query(query, {"facility_name": facility_name})
        return results[0] if results else None
    
    def get_all_locations(self, level: str = "province") -> List[str]:
        """Get all locations at a specific level"""
        query_map = {
            "province": "MATCH (p:Province) RETURN DISTINCT p.name as name ORDER BY name",
            "lga": "MATCH (l:LGA) RETURN DISTINCT l.name as name ORDER BY name",
            "ward": "MATCH (w:Ward) RETURN DISTINCT w.name as name ORDER BY name",
            "facility": "MATCH (f:Facility) RETURN DISTINCT f.facility_name as name ORDER BY name"
        }
        
        query = query_map.get(level, query_map["province"])
        results = self.execute_query(query)
        return [r["name"] for r in results]
    
    def close(self):
        """Close the driver connection"""
        self.driver.close()

    
    def search_indicators_smart(
        self,
        search_term: str,
        year: Optional[int] = None,
        province: Optional[str] = None,
        limit: int = 50 
    ) -> List[Dict[str, Any]]:
        """Smart indicator search with data availability filtering"""
        
        # First, get potential matches with full-text search
        query = """
CALL db.index.fulltext.queryNodes('indicator_search_idx', $search_term) 
YIELD node, score
WITH node, score
WHERE score > 0.1

// Ensure indicator has measurement data
MATCH (m:Measurement)-[:MEASURES]->(node)
WHERE m.indicator_value IS NOT NULL

RETURN node, m, score

        """
        
        params = {"search_term": search_term, "limit": limit}
        
        # Add year filter if provided
        if year:
            query += " AND m.year = $year"
            params["year"] = year
        
        # Add location filter if provided
        # if province:
        #     query += """
        #     OPTIONAL MATCH (c:Country)-[:HAS_PROVINCE]->(p:Province {name: $province})
        #         -[:HAS_LGA]->()-[:HAS_WARD]->()-[:HAS_FACILITY]->()-[:REPORTED]->(m)
        #     """
        #     params["province"] = province
        
        query += """
        WITH node, score, count(DISTINCT m) as data_count
        WHERE data_count > 0
        RETURN node.indicator_key as indicator_key,
            node.indicator_name as indicator_name,
            node.program_id as program_id,
            node.aliases as aliases,
            score,
            data_count
        ORDER BY score DESC, data_count DESC
        LIMIT $limit
        """
        
        return self.execute_query(query, params)

    def get_indicator_data_sample(
        self,
        indicator_key: int,
        year: Optional[int] = None,
        limit: int = 5
    ) -> List[Dict[str, Any]]:
        """Get sample data for an indicator to understand what it contains"""
        
        query = """
        MATCH (m:Measurement)-[:MEASURES]->(i:Indicator {indicator_key: $indicator_key})
        WHERE m.indicator_value IS NOT NULL
        """
        
        params = {"indicator_key": indicator_key, "limit": limit}
        
        if year:
            query += " AND m.year = $year"
            params["year"] = year
        
        query += """
        RETURN i.indicator_name as indicator_name,
            m.indicator_value as value,
            m.year as year,
            m.month as month,
            m.aggregation_type as aggregation_type
        ORDER BY m.indicator_txn_date DESC
        LIMIT $limit
        """
        
        return self.execute_query(query, params)

    def search_indicators_with_data_filter(
        self,
        search_term: str,
        year: Optional[int] = None,
        program_ids: Optional[List[int]] = None,
        limit: int = 200,
        **location_filters  # kept for signature compatibility, ignored inside
    ) -> List[Dict[str, Any]]:
        """
        ULTRA-INTELLIGENT: Use LLM to understand and correct search queries.
        Handles typos, synonyms, abbreviations — location filters disabled (for now).
        """

        logger.info(f"🔍 Original search: '{search_term}', programs={program_ids}, year={year} (location filters ignored)")

        # STEP 1: Expand the query with LLM
        expanded_searches = self._llm_expand_search_query(search_term)
        logger.info(f"🧠 LLM expanded to {len(expanded_searches)} search variations")

        all_results = {}

        for variation in expanded_searches:
            logger.info(f"  🔍 Trying: '{variation}'")

            search_query = """
            CALL db.index.fulltext.queryNodes('indicator_search_idx', $search_term)
            YIELD node, score
            WHERE score > 0.01
            """

            params = {"search_term": variation, "limit": limit}

            # Optional filters
            if program_ids:
                search_query += " AND node.program_id IN $program_ids"
                params["program_ids"] = program_ids

            # if year:
            #     search_query += " AND node.year = $year"
            #     params["year"] = year
            search_query += """
            MATCH (node:Indicator)
            WHERE EXISTS {
                MATCH (node)<-[:MEASURES]-(:Measurement)
            }
            RETURN node.indicator_key AS indicator_key,
                node.indicator_name AS indicator_name,
                node.program_id AS program_id,
                node.aliases AS aliases,
                score
            ORDER BY score DESC
            LIMIT $limit
            """

            # 🔥 Log full query for debugging
            logger.info("🧾 --- Generated Cypher Query ---")
            # logger.info(search_query.strip())
            logger.info("🧩 Parameters: " + str(params))
            logger.info("🧾 -------------------------------")

            try:
                results = self.execute_query(search_query, params)

                for r in results:
                    key = r['indicator_key']
                    if key not in all_results or r['score'] > all_results[key]['score']:
                        all_results[key] = r

            except Exception as e:
                logger.error(f"Search failed for '{variation}': {e}")

        if not all_results:
            logger.warning("❌ No results from expanded searches")
            return []

        final_results = sorted(all_results.values(), key=lambda x: x['score'], reverse=True)

        logger.info(f"✅ Found {len(final_results)} unique indicators")
        for i, r in enumerate(final_results[:5]):
            logger.info(f"  {i+1}. [{r['indicator_key']}] {r['indicator_name']} (score={r.get('score', 0):.2f})")

        # Dummy data_count for UI
        for r in final_results[:200]:
            r['data_count'] = 100

        return final_results[:limit]

    def _llm_expand_search_query(self, search_term: str) -> List[str]:
        """
        Use LLM to expand, correct, and enhance search queries with STRICT relevance
        """
        
        from mcp_server.tools.llm_tools import LLMTools
        
        system_prompt = """You are a medical search query expert. Generate 5-8 precise search variations.

    **CRITICAL RULES:**
    1. **Correct ALL spelling errors**: "Malaaria" → "Malaria"
    2. **Keep user's intent**: If they say "total HIV cases", focus on GENERAL population
    3. **NO overly generic terms**: Don't return just "HIV" - always include context like "HIV cases" or "HIV positive"
    4. **Avoid subset-specific terms**: Don't add "infant", "pregnant", "co-infected" unless user mentioned them
    5. **Prioritize completeness**: "HIV positive people" > "HIV" alone

    **STRICT RELEVANCE - STAY ON TOPIC:**
    - "total HIV cases" → ["HIV cases", "HIV positive", "people tested HIV positive", "HIV confirmed", "individuals with HIV"]
    - "total HIV cases" → NOT ["HIV", "infants with HIV", "pregnant women HIV", "co-infected"]
    
    **Examples:**

    Input: "total HIV cases"
    Output: ["HIV cases", "HIV positive people", "people tested HIV positive", "HIV positive individuals", "number of HIV positive", "HIV confirmed cases"]

    Input: "malaria cases"  
    Output: ["malaria cases", "malaria confirmed", "malaria positive", "confirmed malaria", "malaria diagnosed", "people with malaria"]

    Input: "TB deaths"
    Output: ["TB deaths", "tuberculosis deaths", "TB mortality", "deaths from tuberculosis", "TB died", "tuberculosis mortality rate"]

    **CRITICAL**: 
    - Keep variations SPECIFIC (3+ words preferred)
    - Avoid single-word or 2-letter terms like "HIV" alone
    - Maintain user's scope (total vs subset)

    Return ONLY a JSON array of strings:
    ["variation1", "variation2", "variation3", ...]"""
        
        prompt = f"""User's search query: "{search_term}"

    Generate 5-8 SPECIFIC search variations (3+ words each when possible).
    CRITICAL: If user says "total", avoid subset terms like "infant", "pregnant", "co-infected".

    Search variations:"""
        
        try:
            llm = LLMTools(groq_api_key=settings.GROQ_API_KEY)
            
            response = llm.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1,  # Low for consistency
                max_tokens=500
            )
            
            import json
            parsed = json.loads(response)
            
            # Handle different response formats
            if isinstance(parsed, dict):
                variations = parsed.get('variations') or parsed.get('searches') or list(parsed.values())[0]
            else:
                variations = parsed
            
            if isinstance(variations, list) and len(variations) > 0:
                # ✅ FILTER OUT TOO-SHORT VARIATIONS
                filtered_variations = []
                for v in variations:
                    # Reject single words or 2-letter terms
                    if len(v.split()) >= 2 or len(v) > 5:
                        filtered_variations.append(v)
                    else:
                        logger.warning(f"⚠️ Rejected too-short variation: '{v}'")
                
                logger.info(f"🧠 LLM generated {len(filtered_variations)} FILTERED variations: {filtered_variations[:3]}...")
                return filtered_variations[:8]
            else:
                logger.warning("⚠️ LLM returned invalid format")
                return [search_term]
        
        except Exception as e:
            logger.error(f"❌ LLM expansion failed: {e}")
            return [search_term]


    def _basic_expansion(self, search_term: str) -> List[str]:
        """Fallback: Basic search expansion without LLM"""
        
        expansions = [search_term]
        term_lower = search_term.lower()
        
        # Common medical term corrections
        corrections = {
            "malaaria": "malaria",
            "malaria": "malaria",
            "hiv": "HIV",
            "tb": "tuberculosis",
            "vacination": "vaccination",
            "imunization": "immunization",
            "diagnosd": "diagnosed",
            "positiv": "positive",
            "peopl": "people",
            "casess": "cases"
        }
        
        for wrong, correct in corrections.items():
            if wrong in term_lower:
                corrected = term_lower.replace(wrong, correct)
                if corrected != term_lower:
                    expansions.append(corrected)
        
        # Add common patterns
        if "cases" not in term_lower:
            expansions.append(f"{search_term} cases")
        
        if "positive" not in term_lower and ("hiv" in term_lower or "malaria" in term_lower):
            expansions.append(f"{search_term} positive")
        
        return list(set(expansions))[:5]


    def _search_with_filters(
        self,
        search_term: str,
        program_ids: Optional[List[int]],
        limit: int
    ) -> List[Dict[str, Any]]:
        """Execute search with given filters"""
        
        # Expand search term
        base_terms = search_term.lower().split()
        expanded_terms = self.expand_search_terms(base_terms)
        
        # Build multiple search variations
        search_variations = [
            search_term,
            " ".join(expanded_terms[:5]),
        ]
        
        # Add disease-specific variations
        if "hiv" in search_term.lower():
            search_variations.extend([
                "HIV positive",
                "HIV tested",
                "HIV cases",
                "HIV diagnosis",
                "people tested HIV positive",
                "HTS",
                "human immunodeficiency"
            ])
        
        if "malaria" in search_term.lower():
            search_variations.extend([
                "malaria cases",
                "malaria positive",
                "confirmed malaria",
                "malaria RDT",
                "malaria microscopy",
                "fever malaria"
            ])
        
        if "tb" in search_term.lower() or "tuberculosis" in search_term.lower():
            search_variations.extend([
                "TB cases",
                "tuberculosis positive",
                "TB diagnosed",
                "TB treatment"
            ])
        
        all_results = {}
        
        for variation in search_variations[:10]:
            search_query = """
            CALL db.index.fulltext.queryNodes('indicator_search_idx', $search_term) 
            YIELD node, score
            WHERE score > 0.01
            """
            
            params = {"search_term": variation, "limit": limit}
            
            if program_ids:
                search_query += " AND node.program_id IN $program_ids"
                params["program_ids"] = program_ids
            
            search_query += """
            RETURN node.indicator_key as indicator_key,
                node.indicator_name as indicator_name,
                node.program_id as program_id,
                node.aliases as aliases,
                score
            ORDER BY score DESC
            LIMIT $limit
            """
            
            try:
                results = self.execute_query(search_query, params)
                
                for r in results:
                    key = r['indicator_key']
                    if key not in all_results or r['score'] > all_results[key]['score']:
                        all_results[key] = r
            except Exception as e:
                logger.error(f"Search variation '{variation}' failed: {e}")
        
        final_results = sorted(all_results.values(), key=lambda x: x['score'], reverse=True)
        
        for r in final_results[:20]:
            r['data_count'] = 100
        
        return final_results[:limit]


    def _rank_results_by_relevance(
        self,
        results: List[Dict[str, Any]],
        search_term: str
    ) -> List[Dict[str, Any]]:
        """Use simple string matching to rank results by relevance"""
        
        search_lower = search_term.lower()
        search_words = set(search_lower.split())
        
        for result in results:
            name_lower = result['indicator_name'].lower()
            name_words = set(name_lower.split())
            
            # Calculate overlap score
            overlap = len(search_words.intersection(name_words))
            
            # Boost if search term is substring of name
            if search_lower in name_lower:
                overlap += 5
            
            # Boost for exact word matches
            for word in search_words:
                if len(word) > 3 and word in name_lower:
                    overlap += 2
            
            result['relevance_score'] = overlap
        
        # Sort by relevance
        ranked = sorted(results, key=lambda x: x.get('relevance_score', 0), reverse=True)
        
        logger.info(f"📊 Ranked top 5 by relevance:")
        for i, r in enumerate(ranked[:5]):
            logger.info(f"  {i+1}. [{r['indicator_key']}] {r['indicator_name']} (relevance={r.get('relevance_score', 0)})")
        
        return ranked
    def _simple_search(
        self,
        search_term: str,
        limit: int,
        program_ids: Optional[List[int]] = None
    ) -> List[Dict[str, Any]]:
        """Simple search without pre-filtering"""
        
        logger.info(f"🔍 Running simple search (no pre-filter)")
        
        query = """
        CALL db.index.fulltext.queryNodes('indicator_search_idx', $search_term) 
        YIELD node, score
        WHERE score > 0.1
        """
        
        if program_ids:
            query += " AND node.program_id IN $program_ids"
        
        query += """
        RETURN node.indicator_key as indicator_key,
            node.indicator_name as indicator_name,
            node.program_id as program_id,
            node.aliases as aliases,
            score,
            100 as data_count
        ORDER BY score DESC
        LIMIT $limit
        """
        
        params = {"search_term": search_term, "limit": limit}
        if program_ids:
            params["program_ids"] = program_ids
        
        try:
            results = self.execute_query(query, params, timeout=10)
            logger.info(f"✅ Simple search found {len(results)} matches")
            return results
        except Exception as e:
            logger.error(f"❌ Simple search failed: {e}")
            return []

    def get_program_info(self, program_ids: List[int]) -> List[Dict[str, Any]]:
        """Get program information"""
        
        query = """
        MATCH (p:Program)
        WHERE p.program_id IN $program_ids
        RETURN p.program_id as program_id,
            p.program_name as program_name
        ORDER BY p.program_name
        """
        
        return self.execute_query(query, {"program_ids": program_ids})

    # Medical abbreviations and synonyms
    MEDICAL_TERMS = {
        # --- HIV/AIDS ---
        "hiv": [
            "hiv", "human immunodeficiency virus", "aids", "acquired immunodeficiency syndrome",
            "plhiv", "positive", "infected", "antiretroviral", "art", "arv",
            "viral load", "cd4", "testing", "diagnosed", "seropositive",
            "treatment", "prevention", "prep", "pep", "mother to child transmission",
            "pmct", "hct", "vct", "screening", "counseling", "people living with hiv"
        ],

        # --- Tuberculosis (TB) ---
        "tb": [
            "tb", "tuberculosis", "mycobacterium tuberculosis", "pulmonary tb",
            "extrapulmonary tb", "tb cases", "diagnosed", "sputum positive", 
            "sputum negative", "xdr-tb", "mdr-tb", "drug resistant tb",
            "latent tb", "bacteriologically confirmed", "presumptive tb",
            "tb screening", "tb patients", "tb treatment", "tb cure rate"
        ],

        # --- Malaria ---
        "malaria": [
            "malaria", "plasmodium", "falciparum", "vivax", "malaria cases", 
            "rdt", "rapid diagnostic test", "microscopy", "fever", "bed net",
            "insecticide treated net", "itn", "long lasting insecticidal net",
            "llin", "malaria testing", "malaria positive", "confirmed malaria",
            "malaria prevention", "spraying", "indoor residual spraying", "irs"
        ],

        # --- Immunization / Vaccination ---
        "immunization": [
            "immunization", "vaccination", "vaccine", "immunized", "immunisation",
            "coverage", "doses", "booster", "routine immunization", "expanded programme on immunization",
            "epi", "measles vaccine", "bcg", "opv", "pentavalent", "dtp", "tt", "hpv vaccine",
            "covid vaccine", "influenza vaccine", "fully immunized child"
        ],

        "vaccine": [
            "vaccine", "vaccines", "vaccination", "immunization", "dose", "immunized", "booster",
            "injection", "antigen", "inoculation", "child immunization", "routine vaccination"
        ],

        # --- RMNCAH+N (Reproductive, Maternal, Newborn, Child, Adolescent Health + Nutrition) ---
        "rmncahn": [
            "rmncah", "rmncahn", "reproductive health", "maternal health", "newborn health",
            "child health", "adolescent health", "nutrition", "family health", 
            "antenatal care", "postnatal care", "delivery", "skilled birth attendance", 
            "infant feeding", "exclusive breastfeeding", "stunting", "wasting",
            "malnutrition", "micronutrient", "growth monitoring"
        ],

        # --- Family Planning ---
        "fp": [
            "family planning", "fp", "contraception", "contraceptive", "modern methods", 
            "birth control", "oral pills", "injectable", "implant", "condom", 
            "sterilization", "vasectomy", "iud", "spacing", "fp uptake", "reproductive choice"
        ],

        # --- Elephantiasis (Lymphatic Filariasis) ---
        "elephantiasis": [
            "elephantiasis", "lymphatic filariasis", "filariasis", "swollen leg", 
            "lymphedema", "hydrocele", "filarial infection", "mass drug administration",
            "mda", "deworming", "filarial parasite"
        ],

        # --- Sickle Cell Disease ---
        "sickle_cell": [
            "sickle cell", "sickle cell disease", "scd", "sickle cell anemia", 
            "hbss", "hemoglobinopathy", "crisis", "blood transfusion", "genetic disorder",
            "screening", "hemoglobin electrophoresis"
        ],

        # --- Cervical Cancer ---
        "cervical_cancer": [
            "cervical cancer", "cervix cancer", "pap smear", "hpv", "human papillomavirus", 
            "screening", "visual inspection with acetic acid", "via", "cryotherapy",
            "precancerous lesions", "colposcopy", "hpv vaccination", "pelvic pain", "abnormal bleeding"
        ],

        # --- Arthritis ---
        "arthritis": [
            "arthritis", "osteoarthritis", "rheumatoid arthritis", "joint pain", 
            "inflammation", "stiffness", "swelling", "autoimmune", "gout", 
            "joint deformity", "movement difficulty"
        ],

        # --- Asthma ---
        "asthma": [
            "asthma", "bronchial asthma", "wheezing", "shortness of breath", 
            "coughing", "inhaler", "bronchodilator", "asthma attack", "airway inflammation",
            "chest tightness", "allergic reaction", "trigger"
        ],

        # --- Breast Cancer ---
        "breast_cancer": [
            "breast cancer", "mammary carcinoma", "breast lump", "mammogram", 
            "biopsy", "mastectomy", "lumpectomy", "chemotherapy", "radiotherapy",
            "oncology", "self-examination", "screening", "nipple discharge"
        ],

        # --- Depression / Mental Health ---
        "depression": [
            "depression", "depressive disorder", "mental health", "anxiety", 
            "stress", "sadness", "hopelessness", "suicidal thoughts", "psychotherapy",
            "counseling", "mood disorder", "mental illness"
        ],

        # --- Diabetes ---
        "diabetes": [
            "diabetes", "diabetes mellitus", "type 1 diabetes", "type 2 diabetes",
            "blood sugar", "glucose", "insulin", "hyperglycemia", "hypoglycemia",
            "hba1c", "glycemic control", "metformin", "diabetic patient"
        ],

        # --- Hypertension (High Blood Pressure) ---
        "hypertension": [
            "hypertension", "high blood pressure", "bp", "hypertensive", 
            "blood pressure", "systolic", "diastolic", "cardiovascular risk",
            "stroke", "antihypertensive", "hypertensive crisis"
        ],

        # --- Coronary Heart Disease / Cardiovascular ---
        "coronary_heart_disease": [
            "coronary heart disease", "chd", "ischemic heart disease", 
            "heart attack", "myocardial infarction", "angina", "cardiovascular disease",
            "cad", "heart failure", "atherosclerosis", "cholesterol", "cardiac arrest"
        ],

        # --- Home Accidents ---
        "home_accident": [
            "home accident", "domestic accident", "fall", "burn", "scald", 
            "cut", "poisoning", "household injury", "child accident", 
            "fracture", "injury at home"
        ],

        # --- Road Traffic Accidents ---
        "road_traffic_accident": [
            "road traffic accident", "rta", "vehicle crash", "car accident", 
            "motorcycle accident", "pedestrian injury", "collision", "road injury",
            "trauma", "road death", "transport accident"
        ],

        # --- Snake Bites ---
        "snake_bite": [
            "snake bite", "snake envenomation", "venom", "bite case", 
            "anti-venom", "toxin", "swelling", "pain", "bleeding", "necrosis",
            "emergency", "rural bite"
        ],

        # --- Yaws ---
        "yaws": [
            "yaws", "treponema pallidum pertenue", "skin lesion", "ulcer", 
            "cutaneous infection", "tropical disease", "endemic treponematosis",
            "yaws eradication", "azithromycin treatment"
        ],

        # --- Common / Shared Medical Categories ---
        "cases": ["cases", "people", "patients", "individuals", "persons", "population", "subjects"],
        "positive": ["positive", "confirmed", "diagnosed", "reactive", "infected", "detected"],
        "negative": ["negative", "non-reactive", "not detected", "uninfected", "clear"],
        "test": ["test", "testing", "tested", "screening", "diagnosis", "diagnosed", "assay", "examined"],
        "people": ["people", "patients", "individuals", "population", "clients"],
        "fever": ["fever", "febrile", "pyrexia", "high temperature"],
        "diarrhea": ["diarrhea", "diarrhoea", "loose stool", "watery stool"]
    }


    def expand_search_terms(self, search_terms: List[str]) -> List[str]:
        """
        Expand search terms with medical synonyms and abbreviations
        
        Example:
            ["HIV", "cases"] → ["HIV", "cases", "positive", "people", "diagnosed", "patients"]
        """
        expanded = set()
        
        for term in search_terms:
            term_lower = term.lower().strip()
            expanded.add(term)  # Always include original
            
            # Check if term matches any known medical term
            for key, synonyms in self.MEDICAL_TERMS.items():
                if term_lower == key or term_lower in synonyms:
                    expanded.update(synonyms)
                    break
        
        result = list(expanded)
        logger.info(f"🔍 Expanded search terms: {search_terms} → {result[:10]}...")
        return result