from typing import Dict, Any, List, Optional, Tuple
from services.neo4j_service import Neo4jService
from mcp_server.tools.llm_tools import LLMTools
import logging
import json

logger = logging.getLogger(__name__)


class SmartQueryService:
    """
    Intelligent query service that uses LLM to understand data availability
    and generate appropriate Cypher queries
    """
    
    def __init__(self, neo4j_service: Neo4jService, llm_tools: LLMTools):
        self.neo4j = neo4j_service
        self.llm = llm_tools
    
    def discover_available_data(
        self,
        indicator_keys: List[int],
        requested_year: Optional[int] = None,
        requested_location: Optional[str] = None,
        program_ids: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Discover what data is actually available for the indicators
        Returns: {
            "has_data": bool,
            "available_years": [2020, 2021, 2022],
            "available_locations": ["Lagos", "Kano"],
            "closest_match": {...},
            "suggestions": [...]
        }
        """
        
        logger.info(f"🔍 Discovering available data for indicators: {indicator_keys}")
        logger.info(f"   Requested: year={requested_year}, location={requested_location}, programs={program_ids}")
        
        # Query to find all available data
        discovery_query = """
        MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
        WHERE i.indicator_key IN $indicator_keys
          AND m.indicator_value IS NOT NULL
        """
        
        params = {"indicator_keys": indicator_keys}
        
        if program_ids:
            discovery_query += " AND i.program_id IN $program_ids"
            params["program_ids"] = program_ids
        
        discovery_query += """
        OPTIONAL MATCH (f:Facility)-[:REPORTED]->(m)
        OPTIONAL MATCH (w:Ward)-[:HAS_FACILITY]->(f)
        OPTIONAL MATCH (l:LGA)-[:HAS_WARD]->(w)
        OPTIONAL MATCH (p:Province)-[:HAS_LGA]->(l)
        
        WITH DISTINCT 
             m.year as year, 
             p.name as province,
             count(m) as data_points
        WHERE year IS NOT NULL
        
        RETURN year, 
               collect(DISTINCT province) as provinces,
               sum(data_points) as total_data_points
        ORDER BY year DESC
        """
        
        try:
            results = self.neo4j.execute_query(discovery_query, params)
            
            if not results:
                logger.warning("❌ No data found for any combination")
                return {
                    "has_data": False,
                    "available_years": [],
                    "available_locations": [],
                    "closest_match": None,
                    "suggestions": []
                }
            
            # Extract available years and locations
            available_years = sorted([r['year'] for r in results if r['year']], reverse=True)
            
            all_provinces = set()
            for r in results:
                if r['provinces']:
                    all_provinces.update([p for p in r['provinces'] if p])
            
            available_locations = sorted(list(all_provinces))
            
            logger.info(f"✅ Found data for years: {available_years[:5]}...")
            logger.info(f"✅ Found data for locations: {available_locations[:5]}...")
            
            # Find closest match using LLM
            closest_match = self._find_closest_match(
                requested_year=requested_year,
                requested_location=requested_location,
                available_years=available_years,
                available_locations=available_locations,
                data_summary=results
            )
            
            return {
                "has_data": True,
                "available_years": available_years,
                "available_locations": available_locations,
                "closest_match": closest_match,
                "data_summary": results[:10]  # Top 10 year summaries
            }
        
        except Exception as e:
            logger.error(f"❌ Data discovery failed: {e}", exc_info=True)
            return {
                "has_data": False,
                "available_years": [],
                "available_locations": [],
                "closest_match": None,
                "suggestions": []
            }
    
    def _find_closest_match(
        self,
        requested_year: Optional[int],
        requested_location: Optional[str],
        available_years: List[int],
        available_locations: List[str],
        data_summary: List[Dict]
    ) -> Optional[Dict[str, Any]]:
        """Use LLM to find the closest matching data"""
        
        system_prompt = """You are a data discovery expert. Find the closest match to the user's request.

Given:
- What the user requested
- What data is actually available

Find the BEST MATCH and explain why it's a good alternative.

Return JSON:
{
    "match_found": true,
    "suggested_year": 2023,
    "suggested_location": "Lagos State",
    "confidence": "high",
    "reasoning": "2024 data not available, but 2023 is the most recent year with data for Lagos"
}"""
        
        data_summary_text = json.dumps(data_summary[:5], indent=2, default=str)
        
        prompt = f"""User Requested:
- Year: {requested_year or 'Any'}
- Location: {requested_location or 'Any'}

Available Data:
- Years: {available_years[:10]}
- Locations: {available_locations[:10]}

Recent Data Summary:
{data_summary_text}

Find the closest match to the user's request:"""
        
        try:
            response = self.llm.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1
            )
            
            match = json.loads(response)
            logger.info(f"🎯 LLM found closest match: {match}")
            return match
        
        except Exception as e:
            logger.error(f"LLM match finding failed: {e}")
            
            # Fallback: Return most recent year
            if available_years:
                return {
                    "match_found": True,
                    "suggested_year": available_years[0],
                    "suggested_location": available_locations[0] if available_locations else None,
                    "confidence": "medium",
                    "reasoning": f"Using most recent available year: {available_years[0]}"
                }
            
            return None
    
    def generate_smart_query(
        self,
        indicator_keys: List[int],
        user_query: str,
        available_data: Dict[str, Any],
        requested_filters: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Use LLM to generate the best Cypher query based on available data
        """
        
        system_prompt = """You are a Neo4j Cypher query expert. Generate the optimal query based on:
1. What the user wants
2. What data is actually available
3. The best way to aggregate/filter
4. use year mentioned in the user query , if empty then keep current year, 
5, use_location  : as per mentioned in user query , if empty then keep nigeria  
Return JSON with:
{
    "use_year": 2023,
    "use_location": "Lagos province",
    "aggregation_level": "province",
    "cypher_query": "MATCH ...",
    "explanation": "Using 2023 because..."
}"""
        
        prompt = f"""User Query: "{user_query}"

Requested Filters:
{json.dumps(requested_filters, indent=2)}

Available Data:
{json.dumps(available_data, indent=2, default=str)}

Indicator Keys: {indicator_keys}

Generate the optimal Cypher query to get the user their data:"""
        
        try:
            response = self.llm.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1
            )
            
            query_plan = json.loads(response)
            logger.info(f"🎯 LLM generated query plan: {query_plan.get('explanation')}")
            return query_plan
        
        except Exception as e:
            logger.error(f"Query generation failed: {e}")
            return {}