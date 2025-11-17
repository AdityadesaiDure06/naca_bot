#orchestrator.py
from typing import Dict, Any, List, Optional
import logging
from services.neo4j_service import Neo4jService
from mcp_server.tools.neo4j_tools import Neo4jTools
from mcp_server.tools.llm_tools import LLMTools
from mcp_server.tools.indicator_tools import IndicatorTools
from mcp_server.tools.query_tools import QueryTools
from app.config import get_settings
import json
logger = logging.getLogger(__name__)
settings = get_settings()


class MCPOrchestrator:
    """
    MCP-style orchestrator that directly integrates all tools
    No HTTP needed - direct function calls
    """
    
    def __init__(self):
        # Initialize services
        neo4j_service = Neo4jService()
        
        # Initialize MCP tools
        self.neo4j_tools = Neo4jTools(neo4j_service)
        self.llm_tools = LLMTools(
            groq_api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL
        )
        self.indicator_tools = IndicatorTools(self.neo4j_tools, self.llm_tools)
        self.query_tools = QueryTools(self.neo4j_tools)
        
        logger.info("MCP Orchestrator initialized")
    
    def extract_intent(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Extract intent from user message"""
        try:
            return self.llm_tools.extract_intent(user_message, conversation_history)
        except Exception as e:
            logger.error(f"Intent extraction failed: {e}")
            return {"intent": "UNCLEAR"}
        
# In orchestrator.py:

    def resolve_indicators(
        self,
        search_terms: List[str],
        user_query: str,
        conversation_history: List[Dict[str, str]],
        year: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None,
        program_ids: Optional[List[int]] = None,
        context_indicator_keys: Optional[List[int]] = None  # ✅ NEW
    ) -> Dict[str, Any]:
        """Resolve indicators with context awareness"""
        
        try:
            # ✅ Pass context_indicator_keys to indicator_tools
            selected_keys, clarification = self.indicator_tools.resolve_indicators(
                search_terms=search_terms,
                user_query=user_query,
                conversation_history=conversation_history,
                year=year,
                locations=locations,
                program_ids=program_ids,
                context_indicator_keys=context_indicator_keys  # ✅ NEW
            )
            
            return {
                "selected_keys": selected_keys,
                "clarification_needed": clarification
            }
        
        except Exception as e:
            logger.error(f"Indicator resolution failed: {e}")
            return {
                "selected_keys": None,
                "clarification_needed": None
            }
                
        except Exception as e:
            logger.error(f"Indicator resolution failed: {e}", exc_info=True)
            return {
                "selected_keys": None,
                "clarification_needed": None
            }
    def resolve_locations(self, locations: Dict[str, str]) -> Dict[str, Optional[str]]:
        """Resolve location names"""
        try:
            return self.indicator_tools.resolve_locations(locations)
        except Exception as e:
            logger.error(f"Location resolution failed: {e}")
            return {}
    
    def execute_query(
        self,
        indicator_keys: List[int],
        locations: Optional[Dict[str, str]] = None,
        time_period: Optional[Dict[str, Any]] = None,
        aggregation: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        Execute data query with proper year handling
        
        CRITICAL: 
        - If year is None or "all_years" → Don't filter by year
        - Pass cleaned time_period to query_tools
        """
        try:
            # Clean time_period to handle "all_years"
            cleaned_time_period = self._clean_time_period(time_period)
            
            logger.info(f"🔍 Executing query: indicators={indicator_keys}, time={cleaned_time_period}, locations={locations}")
            
            return self.query_tools.execute_query(
                indicator_keys=indicator_keys,
                locations=locations,
                time_period=cleaned_time_period,
                aggregation=aggregation
            )
        except Exception as e:
            logger.error(f"Query execution failed: {e}", exc_info=True)
            return []
    
    def _clean_time_period(self, time_period: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """
        Clean time_period to handle "all_years" properly
        
        CRITICAL: Convert "all_years" to None (no filter)
        """
        if not time_period:
            return None
        
        cleaned = time_period.copy()
        
        # Handle year field
        year = cleaned.get("year")
        if year is not None:
            if isinstance(year, str) and year.lower() in ["all_years", "all", "all years", "any year", "everything"]:
                logger.info(f"🔧 Converting '{year}' to None (no year filter)")
                cleaned["year"] = None
            elif isinstance(year, str) and year.isdigit():
                cleaned["year"] = int(year)
        
        # Handle start_year
        start_year = cleaned.get("start_year")
        if start_year is not None:
            if isinstance(start_year, str) and start_year.lower() in ["all_years", "all", "all years"]:
                logger.info(f"🔧 Converting start_year '{start_year}' to None")
                cleaned["start_year"] = None
            elif isinstance(start_year, str) and start_year.isdigit():
                cleaned["start_year"] = int(start_year)
        
        # Handle end_year
        end_year = cleaned.get("end_year")
        if end_year is not None:
            if isinstance(end_year, str) and end_year.lower() in ["all_years", "all", "all years"]:
                logger.info(f"🔧 Converting end_year '{end_year}' to None")
                cleaned["end_year"] = None
            elif isinstance(end_year, str) and end_year.isdigit():
                cleaned["end_year"] = int(end_year)
        
        # If all time fields are None, return None
        if all(v is None for k, v in cleaned.items() if k in ["year", "start_year", "end_year", "month"]):
            logger.info(f"📅 All time fields are None - no time filter")
            return None
        
        return cleaned
    
    
    def format_response(
        self,
        data: List[Dict[str, Any]],
        query_context: Dict[str, Any],
        user_query: str
    ) -> str:
        """Format response using LLM"""
        try:
            return self.llm_tools.format_response(data, query_context, user_query)
        except Exception as e:
            logger.error(f"Response formatting failed: {e}")
            return "I found the data but had trouble formatting the response."
     
  
    def generate_clarification(
        self,
        user_query: str,
        options: List[Dict[str, Any]]
    ) -> str:
        """Generate clarification question"""
        try:
            return self.llm_tools.generate_clarification_question(user_query, options)
        except Exception as e:
            logger.error(f"Clarification generation failed: {e}")
            # Fallback
            options_text = "\n".join([
                f"{i+1}. {opt['indicator_name']}"
                for i, opt in enumerate(options[:5])
            ])
            return f"I found multiple matching indicators:\n\n{options_text}\n\nWhich one would you like?"


# Global singleton
_orchestrator: Optional[MCPOrchestrator] = None


def get_orchestrator() -> MCPOrchestrator:
    """Get or create orchestrator singleton"""
    global _orchestrator
    if _orchestrator is None:
        _orchestrator = MCPOrchestrator()
    return _orchestrator