from typing import Optional, Dict, Any, List
from app.models.session import Session
from app.models.schemas import (
    ChatMessage, ChatResponse, MessageRole,
    ConversationState, IndicatorMatch
)
from services.neo4j_service import Neo4jService
from services.llm_service import LLMService
from services.query_engine import QueryEngine
from services.intent_classifier import IntentClassifier
from config import get_settings
import logging

logger = logging.getLogger(__name__)
settings = get_settings()


class ConversationManager:
    def __init__(
        self,
        neo4j_service: Neo4jService,
        llm_service: LLMService
    ):
        self.neo4j = neo4j_service
        self.llm = llm_service
        self.query_engine = QueryEngine(neo4j_service, llm_service)
        self.classifier = IntentClassifier()

    def process_message(
        self,
        session: Session,
        user_message: str
    ) -> ChatResponse:
        """Main message processing logic"""

        # Add user message to history
        session.add_message(
            ChatMessage(role=MessageRole.USER, content=user_message),
            max_history=settings.MAX_CONVERSATION_HISTORY
        )

        # Check if awaiting clarification
        if session.state.pending_clarification:
            return self._handle_clarification_response(session, user_message)

        # Extract intent
        intent_data = self.llm.extract_intent(
            user_message,
            session.get_recent_context()
        )

        intent_type = intent_data.get("intent", "UNCLEAR")

        # Route based on intent
        if intent_type == "GREETING":
            return self._handle_greeting(session, user_message)

        elif intent_type == "GENERAL_QUESTION":
            return self._handle_general_question(session, user_message)

        elif intent_type == "DATA_QUERY":
            return self._handle_data_query(session, user_message, intent_data)

        elif intent_type == "CLARIFICATION_RESPONSE":
            return self._handle_clarification_response(session, user_message)

        else:  # UNCLEAR
            return self._handle_unclear(session, user_message)

    def _handle_greeting(self, session: Session, message: str) -> ChatResponse:
        """Handle greeting messages"""
        response_text = """Hello! I'm your Healthcare Analytics Assistant. I can help you explore healthcare data across Nigeria's 46,000+ facilities.

I can answer questions like:
- "Show me malaria cases in Lagos for 2024"
- "What's the trend of HIV testing in Q1 2025?"
- "Compare vaccination rates across provinces"

What would you like to know?"""

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
        )

        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )

    def _handle_general_question(self, session: Session, message: str) -> ChatResponse:
        """Handle general domain questions without data"""

        system_prompt = """You are a healthcare domain expert. Answer general questions about healthcare,
diseases, indicators, and public health concepts. Be informative but concise.
If the question requires specific data from the database, suggest they ask a data-related query instead."""

        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": message}
        ]

        response_text = self.llm.generate_response(messages, temperature=0.3)

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
        )

        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )

    def _handle_data_query(
        self,
        session: Session,
        message: str,
        intent_data: Dict[str, Any]
    ) -> ChatResponse:
        """Handle data query requests"""

        # Extract time period and locations first
        time_period = intent_data.get("time_period", {})
        location_dict = intent_data.get("locations", {})

        # Build partial context for filtering
        previous_context = session.get_last_query_context()

        # Merge time periods
        if time_period and previous_context and previous_context.time_period:
            time_period = {**previous_context.time_period, **time_period}
        elif not time_period and previous_context and previous_context.time_period:
            time_period = previous_context.time_period

        # Resolve locations
        locations = self.query_engine.resolve_locations(location_dict, previous_context)

        # Resolve indicators WITH LLM assistance
        indicator_terms = intent_data.get("indicators", [])
        indicator_keys, ambiguous_matches = self.query_engine.resolve_indicators(
            indicator_terms,
            user_query=message,
            conversation_history=session.get_recent_context(),
            previous_context=previous_context,
            year=time_period.get("year") if time_period else None,
            locations=locations
        )

        # Check for ambiguous indicators
        if ambiguous_matches and not indicator_keys:
            return self._request_indicator_clarification(
                session, message, ambiguous_matches
            )

        # No indicators found
        if not indicator_keys and not (previous_context and previous_context.indicators):
            return self._handle_no_indicators(session, message)

        # Use resolved or previous indicators
        if not indicator_keys:
            indicator_keys = previous_context.indicators

        # Build full query context
        query_context = QueryContext(
            indicators=indicator_keys,
            locations=locations,
            time_period=time_period,
            aggregation_type=intent_data.get("aggregation") or "sum"
        )

        # Log the query
        logger.info(f"Executing query - Indicators: {indicator_keys}, Year: {time_period.get('year')}, Location: {locations}")

        # Execute query
        try:
            results = self.query_engine.execute_data_query(
                indicator_keys=indicator_keys,
                locations=query_context.locations,
                time_period=query_context.time_period,
                aggregation=query_context.aggregation_type
            )

            if not results:
                # Get indicator name for better error message
                indicator_info = self.neo4j.get_indicator_by_key(indicator_keys[0])
                indicator_name = indicator_info['indicator_name'] if indicator_info else "the specified indicator"

                response_text = f"I found the indicator '{indicator_name}', but there's no data available for:\n\n"
                if time_period.get("year"):
                    response_text += f"• Year: {time_period['year']}\n"
                if locations.get("province"):
                    response_text += f"• Province: {locations['province']}\n"
                response_text += "\nWould you like to try:\n"
                response_text += "• A different year?\n"
                response_text += "• A different location?\n"
                response_text += "• Remove location filters to see country-wide data?"

                session.add_message(
                    ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
                )

                return ChatResponse(
                    response=response_text,
                    session_id=session.session_id,
                    requires_clarification=False
                )

            # Format response
            response_text = self.llm.format_data_response(
                results,
                query_context.model_dump(),
                message
            )

            # Update session state
            session.state.last_query_context = query_context
            session.state.pending_clarification = False
            session.state.clarification_count = 0

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
            )

            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False,
                metadata={"result_count": len(results), "indicator_keys": indicator_keys}
            )

        except Exception as e:
            logger.error(f"Query execution failed: {e}", exc_info=True)
            error_msg = "I encountered an error processing your query. Could you try rephrasing it?"

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=error_msg)
            )

            return ChatResponse(
                response=error_msg,
                session_id=session.session_id,
                requires_clarification=False
            )

    def _request_indicator_clarification(
        self,
        session: Session,
        message: str,
        matches: List[IndicatorMatch]
    ) -> ChatResponse:
        """Request clarification for ambiguous indicators"""

        # Check clarification limit
        if session.state.clarification_count >= settings.MAX_CLARIFICATION_ATTEMPTS:
            return self._handle_max_clarifications(session)

        # Generate clarification question
        clarification_text = self.llm.generate_clarification_question(
            [m.model_dump() for m in matches],
            message
        )

        # Update session state
        session.state.pending_clarification = True
        session.state.clarification_type = "indicator"
        session.state.clarification_options = [
            {
                "index": i + 1,
                "indicator_key": m.indicator_key,
                "indicator_name": m.indicator_name,
                "program_id": m.program_id
            }
            for i, m in enumerate(matches[:5])
        ]
        session.state.clarification_count += 1

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=clarification_text)
        )

        return ChatResponse(
            response=clarification_text,
            session_id=session.session_id,
            requires_clarification=True,
            clarification_options=session.state.clarification_options,
            clarification_count=session.state.clarification_count
        )

    def _handle_clarification_response(
        self,
        session: Session,
        message: str
    ) -> ChatResponse:
        """Handle user's clarification response"""

        if not session.state.pending_clarification:
            return self._handle_unclear(session, message)

        # Extract choice
        choice = self.classifier.extract_clarification_choice(message)

        if choice is None:
            # Couldn't understand clarification
            if session.state.clarification_count >= settings.MAX_CLARIFICATION_ATTEMPTS:
                return self._handle_max_clarifications(session)

            response_text = "I didn't quite catch that. Could you specify which option (1-5) you meant?"

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
            )

            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=True,
                clarification_options=session.state.clarification_options,
                clarification_count=session.state.clarification_count
            )

        # Validate choice
        options = session.state.clarification_options
        if choice < 1 or choice > len(options):
            response_text = f"Please choose a number between 1 and {len(options)}."

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
            )

            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=True,
                clarification_options=options,
                clarification_count=session.state.clarification_count
            )

        # Get selected indicator
        selected = options[choice - 1]
        indicator_key = selected["indicator_key"]

        # Clear clarification state
        session.state.pending_clarification = False
        clarification_type = session.state.clarification_type
        session.state.clarification_type = None
        session.state.clarification_options = None

        # Build query context with selected indicator
        previous_context = session.get_last_query_context()
        query_context = previous_context or self.query_engine.build_query_context({}, None)
        query_context.indicators = [indicator_key]

        # Execute query
        try:
            results = self.query_engine.execute_data_query(
                indicator_keys=[indicator_key],
                locations=query_context.locations,
                time_period=query_context.time_period,
                aggregation=query_context.aggregation_type
            )

            # Get last user query (before clarification)
            original_query = ""
            for msg in reversed(session.conversation_history):
                if msg.role == MessageRole.USER and not self.classifier.extract_clarification_choice(msg.content):
                    original_query = msg.content
                    break

            response_text = self.llm.format_data_response(
                results,
                query_context.model_dump(),
                original_query
            )

            # Update session state
            session.state.last_query_context = query_context
            session.state.clarification_count = 0

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
            )

            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False,
                metadata={"result_count": len(results)}
            )

        except Exception as e:
            logger.error(f"Query execution failed: {e}")
            error_msg = "I encountered an error processing your query. Could you try rephrasing it?"

            session.add_message(
                ChatMessage(role=MessageRole.ASSISTANT, content=error_msg)
            )

            return ChatResponse(
                response=error_msg,
                session_id=session.session_id,
                requires_clarification=False
            )

    def _handle_no_indicators(self, session: Session, message: str) -> ChatResponse:
        """Handle case where no indicators could be found"""

        response_text = """I couldn't identify a specific health indicator from your question. 

Could you specify what you'd like to know about? For example:
- Malaria cases
- HIV testing
- Vaccination coverage
- Disease surveillance metrics

Or try asking in a different way?"""

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
        )

        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )

    def _handle_max_clarifications(self, session: Session) -> ChatResponse:
        """Handle reaching maximum clarification attempts"""

        response_text = """I'm sorry, I'm having trouble understanding what you're looking for. 

Could you try rephrasing your question or asking something else? I'm here to help!"""

        # Reset clarification state
        session.state.pending_clarification = False
        session.state.clarification_type = None
        session.state.clarification_options = None
        session.state.clarification_count = 0

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
        )

        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )

    def _handle_unclear(self, session: Session, message: str) -> ChatResponse:
        """Handle unclear intent"""

        response_text = """I'm not sure I understood that correctly. 

Could you rephrase your question? I can help you with:
- Viewing healthcare data and statistics
- Analyzing trends over time
- Comparing metrics across locations
- General healthcare information

What would you like to know?"""

        session.add_message(
            ChatMessage(role=MessageRole.ASSISTANT, content=response_text)
        )

        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
