"""
Enhanced Conversational Handler for Healthcare Analytics System
This module makes the system fully conversational by intelligently asking for missing information
"""

from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime
import logging
import json
from enum import Enum

logger = logging.getLogger(__name__)


class QueryCompleteness(Enum):
    """Enum for query completeness status"""
    COMPLETE = "complete"
    MISSING_DISEASE = "missing_disease"
    MISSING_YEAR = "missing_year"
    MISSING_LOCATION = "missing_location"
    MULTIPLE_MISSING = "multiple_missing"
    AMBIGUOUS = "ambiguous"


class ConversationalQueryHandler:
    """
    Handles conversational aspects of queries, asking for clarification when needed
    """
    
    def __init__(self, llm_tools):
        self.llm_tools = llm_tools
        self.current_year = datetime.now().year
        
    def analyze_query_completeness(
        self,
        intent: Dict[str, Any],
        user_message: str,
        conversation_history: List[Dict[str, str]] = None
    ) -> Tuple[QueryCompleteness, Dict[str, Any]]:
        """
        Analyze if the query has all required information
        Returns: (completeness_status, missing_info)
        """
        
        missing_info = {}
        
        # Check for indicators/disease
        indicators = intent.get("indicators", [])
        if not indicators or len(indicators) == 0:
            missing_info["disease"] = True
            
        # Check for time period (year)
        time_period = intent.get("time_period", {})
        year = time_period.get("year")
        
        # Special cases where year is not needed
        aggregation = intent.get("aggregation", "")
        skip_year_check = (
            aggregation in ["time_series", "trend", "yearly"] or
            "all years" in user_message.lower() or
            "by year" in user_message.lower() or
            "trend" in user_message.lower() or
            "over time" in user_message.lower()
        )
        
        if not year and not skip_year_check:
            missing_info["year"] = True
            
        # Check for location
        locations = intent.get("locations", {})
        has_location = any([
            locations.get("province"),
            locations.get("lga"),
            locations.get("ward"),
            locations.get("facility")
        ])
        
        # Check if "all" or "nigeria" mentioned (means all locations)
        skip_location_check = (
            "all" in user_message.lower() and "location" in user_message.lower() or
            "nigeria" in user_message.lower() or
            "nationwide" in user_message.lower() or
            "country" in user_message.lower()
        )
        
        if not has_location and not skip_location_check:
            missing_info["location"] = True
            
        # Determine completeness status
        if not missing_info:
            return QueryCompleteness.COMPLETE, {}
        elif len(missing_info) > 1:
            return QueryCompleteness.MULTIPLE_MISSING, missing_info
        elif "disease" in missing_info:
            return QueryCompleteness.MISSING_DISEASE, missing_info
        elif "year" in missing_info:
            return QueryCompleteness.MISSING_YEAR, missing_info
        elif "location" in missing_info:
            return QueryCompleteness.MISSING_LOCATION, missing_info
        else:
            return QueryCompleteness.AMBIGUOUS, missing_info
    
    def generate_clarification_question(
        self,
        completeness: QueryCompleteness,
        missing_info: Dict[str, Any],
        original_query: str,
        conversation_history: List[Dict[str, str]] = None
    ) -> str:
        """
        Generate a natural clarification question based on what's missing
        """
        
        system_prompt = """You are a helpful healthcare data assistant.
        
Generate a SINGLE, natural, conversational question to get the missing information.
Be friendly and specific. Don't list multiple questions - just ask for what's most important.

Examples:
- "Which disease or health indicator are you interested in? For example, malaria, HIV, or vaccination rates?"
- "What year would you like to see the data for? We have information from 2020 to 2024."
- "Which location are you interested in? You can specify a state, LGA, or say 'all of Nigeria'."
"""
        
        context = f"""
User asked: "{original_query}"

Missing information:
{json.dumps(missing_info, indent=2)}

Completeness status: {completeness.value}

Generate ONE natural question to get the most important missing piece:"""
        
        try:
            question = self.llm_tools.chat_with_groq(
                prompt=context,
                system_prompt=system_prompt,
                temperature=0.4
            )
            return question.strip()
            
        except Exception as e:
            logger.error(f"Failed to generate clarification: {e}")
            # Fallback questions
            if completeness == QueryCompleteness.MISSING_DISEASE:
                return "Which health indicator or disease are you looking for? (e.g., malaria, HIV, vaccination)"
            elif completeness == QueryCompleteness.MISSING_YEAR:
                return f"What year would you like to see the data for? We have data from 2020 to {self.current_year}."
            elif completeness == QueryCompleteness.MISSING_LOCATION:
                return "Which location interests you? You can specify a state, LGA, or say 'all of Nigeria'."
            else:
                return "Could you provide more details? I need to know the disease/indicator, year, and location."
    
    def merge_clarification_with_original(
        self,
        original_intent: Dict[str, Any],
        clarification_response: str,
        missing_type: str
    ) -> Dict[str, Any]:
        """
        Intelligently merge the clarification response with the original intent
        """
        
        system_prompt = f"""Extract the {missing_type} information from the user's response.

Return JSON with the extracted information:
- For disease: extract indicator keywords
- For year: extract the year (return current year {self.current_year} if "this year" or "current")
- For location: extract province/state, LGA, ward, or facility name

Be flexible with spelling and variations."""
        
        prompt = f"""User's clarification response: "{clarification_response}"

Extract {missing_type}:"""
        
        try:
            response = self.llm_tools.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1
            )
            
            extracted = json.loads(response)
            
            # Merge with original intent
            merged_intent = original_intent.copy()
            
            if missing_type == "disease" and "indicators" in extracted:
                merged_intent["indicators"] = extracted["indicators"]
                
            elif missing_type == "year" and "year" in extracted:
                if "time_period" not in merged_intent:
                    merged_intent["time_period"] = {}
                merged_intent["time_period"]["year"] = extracted["year"]
                
            elif missing_type == "location" and "location" in extracted:
                merged_intent["locations"] = extracted["location"]
                
            return merged_intent
            
        except Exception as e:
            logger.error(f"Failed to merge clarification: {e}")
            return original_intent
    
    def format_complete_query(self, intent: Dict[str, Any]) -> str:
        """
        Format the complete query in a natural way for confirmation
        """
        
        indicators = intent.get("indicators", [])
        year = intent.get("time_period", {}).get("year", "all years")
        locations = intent.get("locations", {})
        
        # Build location string
        location_str = "Nigeria"
        if locations.get("province"):
            location_str = locations["province"]
        elif locations.get("lga"):
            location_str = locations["lga"]
        elif locations.get("ward"):
            location_str = locations["ward"]
            
        # Build indicator string
        indicator_str = " ".join(indicators[:2]) if indicators else "data"
        
        return f"Looking for {indicator_str} data in {location_str} for {year}..."


class EnhancedConversationManager:
    """
    Enhanced conversation manager that handles the full conversational flow
    """
    
    def __init__(self, llm_tools, orchestrator):
        self.llm_tools = llm_tools
        self.orchestrator = orchestrator
        self.query_handler = ConversationalQueryHandler(llm_tools)
        
    async def process_message(
        self,
        session,
        user_message: str,
        program_ids: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Process a user message with full conversational handling
        """
        
        # Check if this is a response to a clarification
        if session.is_awaiting_clarification():
            return await self._handle_clarification_response(
                session, user_message, program_ids
            )
        
        # Extract intent
        conversation_history = session.get_conversation_for_llm()
        intent = self.orchestrator.extract_intent(user_message, conversation_history)
        
        # Check if it's a data query
        if intent.get("intent") != "DATA_QUERY":
            # Handle other intents normally
            return await self._handle_non_data_query(session, user_message, intent)
        
        # Analyze query completeness
        completeness, missing_info = self.query_handler.analyze_query_completeness(
            intent, user_message, conversation_history
        )
        
        logger.info(f"Query completeness: {completeness.value}")
        logger.info(f"Missing info: {missing_info}")
        
        # If incomplete, ask for clarification
        if completeness != QueryCompleteness.COMPLETE:
            return await self._request_clarification(
                session, intent, completeness, missing_info, user_message
            )
        
        # Query is complete, process it
        confirmation = self.query_handler.format_complete_query(intent)
        session.add_message("system", confirmation)
        
        return await self._execute_complete_query(
            session, user_message, intent, program_ids
        )
    
    async def _request_clarification(
        self,
        session,
        intent: Dict[str, Any],
        completeness: QueryCompleteness,
        missing_info: Dict[str, Any],
        original_query: str
    ) -> Dict[str, Any]:
        """
        Request clarification for missing information
        """
        
        # Generate natural question
        question = self.query_handler.generate_clarification_question(
            completeness,
            missing_info,
            original_query,
            session.get_conversation_for_llm()
        )
        
        # Store state for handling response
        session.state.pending_clarification = True
        session.state.clarification_type = "query_completion"
        session.state.original_intent = intent
        session.state.missing_info = missing_info
        session.state.original_query = original_query
        
        session.add_message("assistant", question)
        
        return {
            "response": question,
            "session_id": session.session_id,
            "requires_clarification": True,
            "clarification_type": "query_completion",
            "missing_fields": list(missing_info.keys())
        }
    
    async def _handle_clarification_response(
        self,
        session,
        user_message: str,
        program_ids: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Handle user's response to clarification request
        """
        
        # Get stored state
        original_intent = session.state.original_intent
        missing_info = session.state.missing_info
        original_query = session.state.original_query
        
        # Check if user is asking a completely new question
        new_intent = self.orchestrator.extract_intent(
            user_message, 
            session.get_conversation_for_llm()
        )
        
        if new_intent.get("topic_change"):
            # User changed topic, start fresh
            session.clear_clarification()
            return await self.process_message(session, user_message, program_ids)
        
        # Merge clarification with original intent
        for missing_type in missing_info.keys():
            original_intent = self.query_handler.merge_clarification_with_original(
                original_intent,
                user_message,
                missing_type
            )
        
        # Check if we now have everything
        completeness, still_missing = self.query_handler.analyze_query_completeness(
            original_intent,
            f"{original_query} {user_message}",
            session.get_conversation_for_llm()
        )
        
        if completeness != QueryCompleteness.COMPLETE and still_missing:
            # Still missing something, ask for it
            return await self._request_clarification(
                session,
                original_intent,
                completeness,
                still_missing,
                original_query
            )
        
        # Now complete, execute query
        session.clear_clarification()
        confirmation = self.query_handler.format_complete_query(original_intent)
        session.add_message("system", confirmation)
        
        return await self._execute_complete_query(
            session,
            f"{original_query} {user_message}",
            original_intent,
            program_ids
        )
    
    async def _execute_complete_query(
        self,
        session,
        user_message: str,
        intent: Dict[str, Any],
        program_ids: Optional[List[int]] = None
    ) -> Dict[str, Any]:
        """
        Execute a complete query with all required information
        """
        
        # This would connect to your existing query execution logic
        # For now, returning a placeholder
        
        logger.info("Executing complete query with intent:")
        logger.info(json.dumps(intent, indent=2))
        
        # Call your existing handle_data_query or similar function
        # return await handle_data_query(session, user_message, intent, self.orchestrator, program_ids)
        
        return {
            "response": f"Query executed successfully with all parameters",
            "session_id": session.session_id,
            "intent": intent,
            "requires_clarification": False
        }
    
    async def _handle_non_data_query(
        self,
        session,
        user_message: str,
        intent: Dict[str, Any]
    ) -> Dict[str, Any]:
        """
        Handle non-data queries (greetings, general questions, etc.)
        """
        
        intent_type = intent.get("intent", "UNCLEAR")
        
        if intent_type == "GREETING":
            response = "Hello! I can help you explore healthcare data. What would you like to know?"
        elif intent_type == "GENERAL_QUESTION":
            response = self._handle_general_question(session, user_message)
        else:
            response = "I'm not sure what you're asking. Could you rephrase your question?"
        
        session.add_message("assistant", response)
        
        return {
            "response": response,
            "session_id": session.session_id,
            "requires_clarification": False
        }
    
    def _handle_general_question(self, session, user_message: str) -> str:
        """
        Handle general conversational questions
        """
        
        system_prompt = """You are a helpful healthcare analytics assistant.
Answer the user's question based on the conversation context."""
        
        context = session.get_conversation_for_llm()
        
        prompt = f"""User asks: "{user_message}"
        and context {context}
        
Provide a helpful response:"""
        
        try:
            return self.llm_tools.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                temperature=0.4
            )
        except:
            return "I can help you explore healthcare data. What would you like to know?"
