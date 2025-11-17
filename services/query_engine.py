from typing import Dict, Any, List, Optional, Tuple
from services.neo4j_service import Neo4jService
from services.llm_service import LLMService
from services.intent_classifier import IntentClassifier
from app.models.schemas import QueryContext, IndicatorMatch
from config import get_settings
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


class QueryEngine:
    def __init__(self, neo4j_service: Neo4jService, llm_service: LLMService):
        self.neo4j = neo4j_service
        self.llm = llm_service
        self.classifier = IntentClassifier()
    
    def search_indicators_with_llm(
        self,
        search_terms: List[str],
        user_query: str,
        conversation_history: List,
        year: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None
    ) -> Tuple[Optional[List[int]], Optional[List[IndicatorMatch]]]:
        """
        Two-stage search: Neo4j filtering + LLM selection
        Returns: (selected_keys, clarification_matches)
        """
        
        # Combine search terms
        combined_search = " ".join(search_terms)
        
        logger.info(f"Searching for indicators: {combined_search}")
        
        # Stage 1: Neo4j full-text search with data filtering (top 200)
        province =  None
        
        candidates = self.neo4j.search_indicators_smart(
            search_term=combined_search,
            year=year,
            province=province,
            limit=200
        )
        
        if not candidates:
            logger.warning("No indicator candidates found")
            return (None, None)
        
        logger.info(f"Found {len(candidates)} candidate indicators")
        
        # Stage 2: LLM selection from top candidates
        llm_result = self.llm.select_best_indicator(
            user_query=user_query,
            indicator_candidates=candidates[:200],  # Send top 20 to LLM
            conversation_history=conversation_history
        )
        
        logger.info(f"LLM selection result: {llm_result}")
        
        if llm_result.get("action") == "SELECT":
            # Single indicator selected
            selected_key = llm_result.get("selected_indicator_key")
            if selected_key:
                logger.info(f"LLM selected indicator: {selected_key}")
                return ([selected_key], None)
        
        elif llm_result.get("action") == "CLARIFY":
            # Multiple indicators need clarification
            clarification_keys = llm_result.get("clarification_needed", [])
            
            if clarification_keys:
                # Get full details for clarification indicators
                clarification_matches = []
                for candidate in candidates:
                    if candidate['indicator_key'] in clarification_keys:
                        clarification_matches.append(IndicatorMatch(
                            indicator_key=candidate['indicator_key'],
                            indicator_name=candidate['indicator_name'],
                            program_id=candidate['program_id'],
                            aliases=candidate.get('aliases', []),
                            similarity_score=candidate.get('score', 0.5)
                        ))
                
                if clarification_matches:
                    logger.info(f"LLM requesting clarification for {len(clarification_matches)} indicators")
                    return (None, clarification_matches[:5])
        
        # Fallback: Use top match from Neo4j
        top_match = candidates[0]
        logger.info(f"Fallback to top Neo4j match: {top_match['indicator_key']}")
        
        return ([top_match['indicator_key']], None)
    
    def resolve_indicators(
        self,
        indicator_terms: List[str],
        user_query: str,
        conversation_history: List,
        previous_context: Optional[QueryContext] = None,
        year: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None
    ) -> Tuple[Optional[List[int]], Optional[List[IndicatorMatch]]]:
        """
        Resolve indicator terms to indicator keys using LLM-enhanced search
        Returns: (resolved_keys, ambiguous_matches)
        """
        
        # Check if referencing previous context
        if not indicator_terms and previous_context and previous_context.indicators:
            logger.info("Using indicators from previous context")
            return (previous_context.indicators, None)
        
        if not indicator_terms:
            logger.warning("No indicator terms provided")
            return (None, None)
        
        # Use LLM-enhanced search
        return self.search_indicators_with_llm(
            search_terms=indicator_terms,
            user_query=user_query,
            conversation_history=conversation_history,
            year=year,
            locations=locations
        )
    
    def fuzzy_match_location(self, location_name: str, level: str) -> Optional[str]:
        """Fuzzy match location name"""
        all_locations = self.neo4j.get_all_locations(level)
        
        best_match = None
        best_score = 0.0
        
        location_name_lower = location_name.lower()
        
        for location in all_locations:
            location_lower = location.lower()
            
            # Exact match
            if location_name_lower == location_lower:
                return location
            
            # Contains match
            if location_name_lower in location_lower or location_lower in location_name_lower:
                score = 0.9
            else:
                score = self.classifier.similarity_score(location_name, location)
            
            if score > best_score and score >= settings.SIMILARITY_THRESHOLD:
                best_score = score
                best_match = location
        
        return best_match
    
    def resolve_locations(
        self,
        location_dict: Dict[str, str],
        previous_context: Optional[QueryContext] = None
    ) -> Dict[str, Optional[str]]:
        """Resolve location names with fuzzy matching"""
        
        resolved = {}
        
        # Check for references to previous context
        if not location_dict and previous_context and previous_context.locations:
            return previous_context.locations
        
        for level, name in location_dict.items():
            if name:
                matched = self.fuzzy_match_location(name, level)
                if matched:
                    resolved[level] = matched
                    logger.info(f"Matched location: {name} -> {matched} ({level})")
                else:
                    logger.warning(f"Could not match location: {name} ({level})")
                    resolved[level] = None
            else:
                resolved[level] = None
        
        # Inherit from previous context if not specified
        if previous_context and previous_context.locations:
            for level, value in previous_context.locations.items():
                if level not in resolved or resolved[level] is None:
                    resolved[level] = value
        
        return resolved
    
    def execute_data_query(
        self,
        indicator_keys: List[int],
        locations: Optional[Dict[str, str]] = None,
        time_period: Optional[Dict[str, Any]] = None,
        aggregation: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Execute data query against Neo4j"""
        
        locations = locations or {}
        time_period = time_period or {}

        # Normalize location keys
        normalized_locations = {}
        for key, value in locations.items():
            k = key.lower()
            if k == "state":
                normalized_locations["province"] = value
            elif k == "district":
                normalized_locations["lga"] = value
            elif k == "ward":
                normalized_locations["ward"] = value
            elif k == "facility":
                normalized_locations["facility"] = value
            else:
                normalized_locations[k] = value

        # Determine query type
        if aggregation in ["trend", "time_series"]:
            # Time series query
            group_by = "month"
            if time_period.get("quarter"):
                group_by = "quarter"
            
            return self.neo4j.get_time_series(
                indicator_keys=indicator_keys,
                group_by=group_by,
                year=time_period.get("year"),
                **normalized_locations
            )

        elif aggregation in ["average", "sum", "comparison"]:
            # Aggregation query
            level = "country"
            if not normalized_locations.get("province"):
                level = "country"
            elif normalized_locations.get("province") and not normalized_locations.get("lga"):
                level = "province"
            elif normalized_locations.get("lga") and not normalized_locations.get("ward"):
                level = "lga"
            elif normalized_locations.get("ward") and not normalized_locations.get("facility"):
                level = "ward"
            else:
                level = "facility"
            
            return self.neo4j.aggregate_measurements(
                indicator_keys=indicator_keys,
                aggregation_level=level,
                year=time_period.get("year"),
                month=time_period.get("month"),
                province=normalized_locations.get("province"),
                lga=normalized_locations.get("lga"),
                ward=normalized_locations.get("ward"),
                facility=normalized_locations.get("facility")
            )

        else:
            # Raw measurements query - aggregate by default for large datasets
            return self.neo4j.aggregate_measurements(
                indicator_keys=indicator_keys,
                aggregation_level="country",
                year=time_period.get("year"),
                month=time_period.get("month"),
                province=normalized_locations.get("province"),
                lga=normalized_locations.get("lga"),
                ward=normalized_locations.get("ward"),
                facility=normalized_locations.get("facility")
            )

    def build_query_context(
        self,
        intent_data: Dict[str, Any],
        user_query: str,
        conversation_history: List,
        previous_context: Optional[QueryContext] = None
    ) -> QueryContext:
        """Build complete query context from intent and previous context"""
        
        context = QueryContext()
        
        # Handle time period first
        time_period = intent_data.get("time_period", {})
        if time_period:
            context.time_period = time_period
        elif previous_context and previous_context.time_period:
            context.time_period = {**previous_context.time_period, **time_period}
        
        # Handle locations
        location_dict = intent_data.get("locations", {})
        context.locations = self.resolve_locations(location_dict, previous_context)
        
        # Handle indicators with LLM-enhanced search
        indicator_terms = intent_data.get("indicators", [])
        if indicator_terms:
            resolved_keys, _ = self.resolve_indicators(
                indicator_terms,
                user_query,
                conversation_history,
                previous_context,
                year=context.time_period.get("year") if context.time_period else None,
                locations=context.locations
            )
            context.indicators = resolved_keys
        elif previous_context and previous_context.indicators:
            context.indicators = previous_context.indicators
        
        # Handle aggregation
        context.aggregation_type = intent_data.get("aggregation") or "sum"
        
        return context