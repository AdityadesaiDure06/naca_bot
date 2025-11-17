#query_builder
from typing import Dict, Any, List, Optional


class CypherQueryBuilder:
    """Helper class to build Cypher queries dynamically"""
    
    @staticmethod
    def build_location_match(
        country: Optional[str] = None,
        province: Optional[str] = None,
        lga: Optional[str] = None,
        ward: Optional[str] = None,
        facility: Optional[str] = None
    ) -> tuple[str, List[str], Dict[str, Any]]:
        """
        Build location match pattern
        Returns: (match_pattern, where_clauses, parameters)
        """
        
        match_parts = ["(c:Country)"]
        where_clauses = []
        params = {}
        
        if country:
            where_clauses.append("c.name = $country")
            params["country"] = country
        
        if province:
            match_parts.append("-[:HAS_PROVINCE]->(p:Province)")
            where_clauses.append("p.name = $province")
            params["province"] = province
        
        if lga:
            match_parts.append("-[:HAS_LGA]->(l:LGA)")
            where_clauses.append("l.name = $lga")
            params["lga"] = lga
        
        if ward:
            match_parts.append("-[:HAS_WARD]->(w:Ward)")
            where_clauses.append("w.name = $ward")
            params["ward"] = ward
        
        match_parts.append("-[:HAS_FACILITY]->(f:Facility)")
        
        if facility:
            where_clauses.append("f.facility_name = $facility")
            params["facility"] = facility
        
        match_pattern = "".join(match_parts)
        return match_pattern, where_clauses, params
    
    @staticmethod
    def build_time_filters(
        year: Optional[int] = None,
        month: Optional[int] = None,
        quarter: Optional[int] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None
    ) -> tuple[List[str], Dict[str, Any]]:
        """
        Build time filter clauses
        Returns: (where_clauses, parameters)
        """
        
        where_clauses = []
        params = {}
        
        if year:
            where_clauses.append("m.year = $year")
            params["year"] = year
        
        if month:
            where_clauses.append("m.month = $month")
            params["month"] = month
        
        if quarter:
            where_clauses.append("m.quarter = $quarter")
            params["quarter"] = quarter
        
        if start_date:
            where_clauses.append("m.indicator_txn_date >= date($start_date)")
            params["start_date"] = start_date
        
        if end_date:
            where_clauses.append("m.indicator_txn_date <= date($end_date)")
            params["end_date"] = end_date
        
        return where_clauses, params