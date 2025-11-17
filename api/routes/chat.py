#chat.py
from fastapi import APIRouter, Depends, HTTPException, Request
from typing import Optional, List
from pydantic import BaseModel
from services.session_service import SessionService
from services.orchestrator import MCPOrchestrator
from services.orchestrator import get_orchestrator
from deep_translator import GoogleTranslator
import logging
import json
import re
from typing import Optional, List, Dict, Any
from services.chart_service import get_chart_service  # ADD THIS LINE
import uuid
import json


logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)
logger.info("Logger initialized at INFO level for api.routes.chat")
session_service = SessionService()

# Global variable to store detected language
router = APIRouter()

def detect_language_with_groq(user_query: str, orchestrator, session=None) -> str:
    """
    Detect language of user query.
    For numeric/short queries, use the last detected language from session.
    """
    # Check if query is just a number or very short (likely a selection)
    query_stripped = user_query.strip()
    
    # If it's numeric or very short AND we have a previous language, use that
    if (query_stripped.isdigit() or len(query_stripped) <= 3) and session:
        previous_lang = session.metadata.get('detected_language', 'en')
        logger.info(f"[LANG DETECT] Query '{user_query}' is numeric/short - using previous language: {previous_lang}")
        
        return previous_lang
    
    # Check if it's a contextual query pattern that should preserve language
    words = query_stripped.lower().split()
    
    # Pattern 1: "year location" (e.g., "2024 nigeria", "2022 lagos")
    if len(words) == 2 and words[0].isdigit() and session:
        previous_lang = session.metadata.get('detected_language', 'en')
        logger.info(f"[LANG DETECT] Query '{user_query}' is year+location - using previous language: {previous_lang}")
        
        return previous_lang
    
    # Pattern 2: "year to/a year location" (e.g., "2015 a 2021 nigeria", "2015 to 2021 nigeria")
    if len(words) >= 3 and words[0].isdigit() and session:
        
        # Check if it's a year range pattern
        if words[1].lower() in ['to', 'a', '-', 'till', 'until', 'through']:
            previous_lang = session.metadata.get('detected_language', 'en')
            logger.info(f"[LANG DETECT] Query '{user_query}' is year range+location - using previous language: {previous_lang}")
            return previous_lang
        
        # Also check if second word is a year (handles "2015 2021 nigeria")
        if len(words[1]) == 4 and words[1].isdigit():
            previous_lang = session.metadata.get('detected_language', 'en')
            logger.info(f"[LANG DETECT] Query '{user_query}' is year range+location - using previous language: {previous_lang}")
            
            return previous_lang
    
    # Pattern 3: Chart type requests (visual words like "show", "display", "graph", "chart")
    # These are contextual follow-ups
    chart_keywords = ['show', 'display', 'graph', 'chart', 'plot', 'visualize', 'visual',
                      'mostrar', 'gráfico', 'línea', 'barra', 'barras', 'pastel']
    
    if any(keyword in query_stripped.lower() for keyword in chart_keywords) and session:
        
        # If it contains chart keywords and is relatively short, likely a follow-up
        if len(words) <= 8:  # Reasonable length for a chart request
            previous_lang = session.metadata.get('detected_language', 'en')
            logger.info(f"[LANG DETECT] Query '{user_query}' appears to be chart request - using previous language: {previous_lang}")
            return previous_lang
    
    # Pattern 4: If there's an active indicator in context, preserve language for follow-ups
    # This catches cases where user is providing additional context (year, location, etc.)
    if session and session.context and getattr(session.context, "indicators", None):
        indicators = getattr(session.context, "indicators", {}) or {}

        if indicators.get('names') or indicators.get('keys'):
            # User has selected an indicator, any short query is likely contextual
            
            if len(words) <= 6:  # Short contextual queries
                previous_lang = session.metadata.get('detected_language', 'en')
                logger.info(f"[LANG DETECT] Active indicator in context, short query - using previous language: {previous_lang}")
                
                return previous_lang
    
    system_prompt = (
        "You are a language detection expert. Detect the language of the following user query. "
        "Respond ONLY with the ISO 639-1 language code (e.g., 'en', 'es', 'fr', 'pt', 'ig', 'yo', 'ha', 'pcm'). "
        "IMPORTANT: Return ONLY the 2-letter code, nothing else."
    )
    
    prompt = f"User query: {user_query}\nLanguage code:"
   
    try:
        response = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.0
        )
        
        # Remove thinking tags first
        cleaned_response = response.split("</think>")[-1].strip().lower()
        
        # Remove common markdown/formatting
        cleaned_response = cleaned_response.replace("```", "").replace("**", "").strip()
        
        logger.info(f"[LANG RAW RESPONSE] Groq returned: {response}")
        logger.info(f"[LANG CLEANED] Cleaned response: {cleaned_response}")
        
        # Look for 2-letter language codes
        matches = re.findall(r"\b([a-z]{2})\b", cleaned_response)
        
        if matches:
            code = matches[0]
            logger.info(f"✅ Language Detected: {code}")
            return code
        
        logger.warning(f"⚠️ No language code found in response, defaulting to 'en'")
        return previous_lang
        
    except Exception as e:
        logger.error(f"❌ Language detection failed: {e}")
        # Return previous language if available, otherwise default to 'en'
        if session and 'detected_language' in session.metadata:
            return session.metadata.get('detected_language', 'en')
        return "en"


def translate_to_english(text: str, source_lang: str) -> str:
    """
    Translate text to English if it's not already in English.
    Returns original text if translation fails or source is already English.
    """
    if source_lang == 'en':
        logger.info("[TRANSLATE] Text already in English, no translation needed")
        return text
    
    try:
        logger.info(f"[TRANSLATE] Translating from {source_lang} to English: {text}")
        translated = GoogleTranslator(source=source_lang, target='en').translate(text)
        logger.info(f"[TRANSLATE] Translation result: {translated}")
        return translated
    except Exception as e:
        logger.error(f"[TRANSLATE] Translation to English failed: {e}")
        return text  # Return original if translation fails


def translate_from_english(text: str, target_lang: str) -> str:
    """
    Translate text from English to target language.
    Returns original text if translation fails or target is already English.
    """
    if target_lang == 'en':
        logger.info("[TRANSLATE] Target is English, no translation needed")
        return text
    
    try:
        logger.info(f"[TRANSLATE] Translating from English to {target_lang}")
        translated = GoogleTranslator(source='en', target=target_lang).translate(text)
        logger.info(f"[TRANSLATE] Translation successful")
        return translated
    except Exception as e:
        logger.error(f"[TRANSLATE] Translation from English failed: {e}")
        return text  # Return original if translation fails


def clean_qwen_response(text: str) -> str:
    """
    Remove thinking/reasoning tags from Qwen model responses.
    Qwen models often wrap their reasoning in <think>...</think> tags.
    """
    import re
    
    if not text:
        return text
    
    # Remove <think>...</think> blocks (case-insensitive, handles multiline)
    text = re.sub(r'<think>.*?</think>', '', text, flags=re.IGNORECASE | re.DOTALL)
    
    # Remove <thinking>...</thinking> blocks
    text = re.sub(r'<thinking>.*?</thinking>', '', text, flags=re.IGNORECASE | re.DOTALL)
    
    # Remove any other common reasoning markers
    text = re.sub(r'<reason>.*?</reason>', '', text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r'<reasoning>.*?</reasoning>', '', text, flags=re.IGNORECASE | re.DOTALL)
    
    # Clean up multiple newlines and extra whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = text.strip()
    
    return text

class ChatStartRequest(BaseModel):
    source: str
    session_id: str
    user_id: str
    query: str  # ← Frontend sends "query" not "message"
    web_search_flag: Optional[str] = "N"

class ChatStartResponse(BaseModel):
    status: str
    session_id: str
    message: str

class ChatStatusResponse(BaseModel):
    status: str
    session_id: str
    is_complete: bool
    current_step: Optional[str] = None

class ChatResponse(BaseModel):
    response: str
    session_id: str
    requires_clarification: bool = False
    clarification_options: Optional[List[dict]] = None
    clarification_count: int = 0
    metadata: Optional[dict] = None
    timestamp: str = None
    chart: Optional[str] = None  # ✅ FIXED: Changed from str to Optional[str]
    
    def __init__(self, **data):
        if 'timestamp' not in data or data['timestamp'] is None:
            from datetime import datetime
            data['timestamp'] = datetime.now().isoformat()
        super().__init__(**data)


# ============================================================================
# MAIN CHAT ENDPOINT
# ============================================================================

# Add these new handler functions to your existing chat.py

@router.post("/webBotService/botService-generate-narrative", response_model=ChatStartResponse)
async def chat_start(
    request: Request,
    chat_request: ChatStartRequest,
    orchestrator: MCPOrchestrator = Depends(get_orchestrator)
):
    """
    API 1: Start processing the chat request
    Returns immediately after starting the process
    """
    session_id = chat_request.session_id
    if not session_id:
        raise HTTPException(status_code=400, detail="session_id is required")
    
    session = session_service.get_session(session_id)
    logger.info(f"🚀 Starting chat processing for session: {session_id}")
    
    try:
        # Detect language and assign to global
        original_query = chat_request.query
        logger.info(f"[LANG DETECT] Detecting language for query: {original_query}")
        detected_language = detect_language_with_groq(original_query, orchestrator, session)
        logger.info(f"[LANG DETECT] Detected language: {detected_language}")

        # Store detected language in session metadata
        session.metadata['detected_language'] = detected_language
        session.metadata['original_query'] = original_query  # Keep original for reference
        
        # Step 2: Translate to English if needed
        english_query = translate_to_english(original_query, detected_language)
        logger.info(f"[LANG PROCESS] Processing query in English: {english_query}")

        # Store the request in session metadata for processing
        session.metadata['processing_request'] = {
            'message': english_query,  # Use translated English query for processing
            'original_message': original_query,  # Keep original for logs
            'status': 'started',
            'current_step': 'Initializing...',
            'source': chat_request.source,
            'user_id': chat_request.user_id,
            'web_search_flag': chat_request.web_search_flag
        }

        # Add user message to conversation (store original for context)
        session.add_message("user", original_query)
        session_service.save_session(session)

        # Start async processing (non-blocking)
        import asyncio
        asyncio.create_task(process_chat_async(session_id, english_query, orchestrator))  # ← Changed

        return ChatStartResponse(
            status="started",
            session_id=session_id,
            message="Processing your request..."
        )
    except Exception as e:
        logger.error(f"❌ Error starting chat: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
    
@router.get("/webBotService/current_status")
async def chat_status(
    session_id: str,
    request: Request
):
    """
    API 2: Check the processing status
    Poll this endpoint to check if processing is complete
    """
    session = session_service.get_session(session_id)
    
    if not session:
        # Return format matching frontend expectation
        return {"status": "unknown"}
    
    processing_request = session.metadata.get('processing_request', {})
    status_text = processing_request.get('current_step', 'Processing...')
    
    # Check if completed
    if processing_request.get('status') == 'completed':
        status_text = 'Processing finished, Displaying results'
    elif processing_request.get('status') == 'error':
        status_text = f"Error: {processing_request.get('current_step', 'Unknown error')}"
    
    logger.info(f"📊 Status check for {session_id}: {status_text}")
    
    # Return format matching frontend expectation
    return {"status": status_text}

@router.get("/webBotService/get_narrative")
async def chat_result(
    session_id: str,
    request: Request
):
    """
    API 3: Get the final result
    Call this after status shows 'Processing finished, Displaying results'
    """
    session = session_service.get_session(session_id)
    
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")
    
    processing_request = session.metadata.get('processing_request', {})
    status = processing_request.get('status')
    
    if status != 'completed':
        raise HTTPException(
            status_code=400, 
            detail=f"Processing not complete. Current status: {status}"
        )
    
    # Get the stored result
    result = processing_request.get('result')
    
    if not result:
        raise HTTPException(status_code=500, detail="Result not found")
    
    # Extract response and build narrative response matching frontend expectation
    narrative = result.get('response', '')
    chart_data = result.get('chart', None)

    narrative = clean_qwen_response(narrative)

    # Get detected language from session
    detected_language = session.metadata.get('detected_language', 'en')
    logger.info(f"[LANG RETURN] Detected language from session: {detected_language}")

    # Translate narrative back to user's language if needed
    if detected_language != "en" and narrative:
        logger.info(f"[LANG RETURN] Translating narrative to {detected_language}")
        narrative = translate_from_english(narrative, detected_language)

    # Apply formatting
    narrative = re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", narrative)
    
    # Generate a message_id
    message_id = session_id

    # Clean up processing metadata
    session.metadata.pop('processing_request', None)
    session_service.save_session(session)

    logger.info(f"✅ Returning narrative for session: {session_id}")

    # Build charts array
    charts = []
    if chart_data:
        # Extract just the base64 part (remove the data:image/png;base64, prefix)
        if isinstance(chart_data, str):
            if chart_data.startswith('data:image/png;base64,'):
                # Remove the prefix to get just the base64 string
                base64_only = chart_data.replace('data:image/png;base64,', '')
                charts.append(base64_only)
            else:
                # Already just base64
                charts.append(chart_data)
        elif isinstance(chart_data, dict) and 'image' in chart_data:
            image_data = chart_data['image']
            if image_data.startswith('data:image/png;base64,'):
                base64_only = image_data.replace('data:image/png;base64,', '')
                charts.append(base64_only)
            else:
                charts.append(image_data)

    logger.info(f"📊 Charts to return: {len(charts)} chart(s)")

    return {
        "narrative": narrative,
        "message_id": message_id,
        "charts": charts  # Array of base64 strings (without data URI prefix)
    }

async def process_chat_async(
    session_id: str,
    user_message: str,
    orchestrator: MCPOrchestrator
):
    """
    Background processing function that executes the full chat logic
    Updates session metadata with status and result
    """
    session = session_service.get_session(session_id)
    
    try:
        # Update status helper
        def update_status(step: str):
            processing_request = session.metadata.get('processing_request', {})
            processing_request['current_step'] = step
            session.metadata['processing_request'] = processing_request
            session_service.save_session(session)
            logger.info(f"📍 {step}")
        
        update_status("Parsing message...")
        
        # Hardcode program_ids to [1]
        program_ids = [1]
        year_override = None
        location_override = None
        location_type_override = None
        
        logger.info(f"🎯 Using hardcoded program_ids: {program_ids}")
        session.metadata['program_ids'] = program_ids
        
        conversation_history = session.get_conversation_for_llm()
        
        update_status("Detecting context...")
        
        # Enhanced: Detect and rephrase with context extraction
        parsed_response = detect_and_rephrase(session, conversation_history, user_message, orchestrator)
        
        # Get persistent context
        context = session.get_persistent_context()
        
        # Extract from parsed response
        indicator_value = parsed_response.get("indicator")
        year_value = parsed_response.get("year")
        location_value = parsed_response.get("location")
        location_type = parsed_response.get("location_type")
        chart_type_value = parsed_response.get("chart_type")
        show_by_month = parsed_response.get("show_by_month", False)
        month_value = parsed_response.get("month")

        # ✅ CRITICAL FIX: Handle indicator context
        is_new_indicator = False
        if indicator_value == "previous":
            # User wants to reuse previous indicator
            is_new_indicator = False
            if context.indicator_keys or context.indicator_names:
                indicator_value = context.indicator_names[0] if context.indicator_names else None
                logger.info(f"♻️ Using indicator from context: {indicator_value}")
        elif indicator_value:
            # User specified a NEW indicator
            is_new_indicator = True
            logger.info(f"🆕 NEW indicator detected: {indicator_value}")
            
            # Preserve location and chart type when updating indicators
            session.context.clear(preserve_location=True, preserve_chart_type=True)
            session.context.update_indicators(keys=[], names=[indicator_value])
        else:
            # No indicator specified - preserve existing context
            if context.indicator_names:
                indicator_value = context.indicator_names[0]
                logger.info(f"♻️ Using existing indicator from context: {indicator_value}")
            
        # ✅ CRITICAL: Only reuse year/location if NOT a new indicator
        if is_new_indicator:
            # New indicator = ask for context if missing
            logger.info("🔄 New indicator - context should be collected")
            
            # Use year from query if provided, otherwise set to None (will trigger collection)
            if not year_value or str(year_value).strip().lower() in ("null", "none", ""):
                year_value = None
                logger.info("📅 Year not provided for new indicator")
            
            # Use location from query if provided, otherwise set to None
            if not location_value or str(location_value).strip().lower() in ("null", "none", ""):
                location_value = None
                location_type = None
                logger.info("📍 Location not provided for new indicator")
            
        else:
            # Context reference = reuse year/location
            logger.info("♻️ Context reference - reusing year/location")
            
            # Apply logic for year
            if not year_value or str(year_value).strip().lower() in ("null", "none", ""):
                year_value = context.year
                logger.info(f"♻️ Using year from context: {year_value}")
            
            # Apply logic for location
            if not location_value or str(location_value).strip().lower() in ("null", "none", ""):
                if context.location:
                    location_value = list(context.location.values())[0] if context.location else None
                    location_type = list(context.location.keys())[0] if context.location else None
                    logger.info(f"♻️ Using location from context: {location_type}={location_value}")
            
            # Apply logic for chart type
            if not chart_type_value:
                chart_type_value = context.chart_type
                if chart_type_value:
                    logger.info(f"♻️ Using chart type from context: {chart_type_value}")

        # Apply logic for month (always inherit if not specified)
        if not month_value or len(month_value) == 0:
            month_value = context.month
            if month_value:
                logger.info(f"♻️ Using month from context: {month_value}")
        else:
            if show_by_month:
                month_value = ["jan","feb","mar","apr","may","jun",
                            "jul","aug","sep","oct","nov","dec"]
                logger.info(f"📅 Expanding to all months for breakdown")
            logger.info(f"📅 Using months from query: {month_value}")

        # Update context with resolved values
        if year_value:
            session.update_persistent_context(year=year_value)
        if location_value and location_type:
            session.update_persistent_context(location={location_type: location_value})
        if chart_type_value:
            session.update_persistent_context(chart_type=chart_type_value)
        # Apply logic for month
        if not month_value or len(month_value) == 0:
            month_value = context.month
            if month_value:
                logger.info(f"♻️ Using month from context: {month_value}")
        else:
            if show_by_month:
                month_value = ["jan","feb","mar","apr","may","jun",
                            "jul","aug","sep","oct","nov","dec"]
                logger.info(f"📅 Expanding to all months for breakdown")
            logger.info(f"📅 Using months from query: {month_value}")

        if indicator_value == "previous":
            if context.indicator_keys:
                indicator_value = context.indicator_names[0] if context.indicator_names else None
                logger.info(f"♻️ Using indicator from context: {indicator_value}")
            else:
                indicator_value = None
        elif indicator_value:
            logger.info(f"🆕 New indicator detected: {indicator_value}")
        
        # Apply logic for year
        if not year_value or str(year_value).strip().lower() in ("null", "none", ""):
            year_value = context.year
            logger.info(f"♻️ Using year from context: {year_value}")
        
        # Apply logic for location
        if not location_value or str(location_value).strip().lower() in ("null", "none", ""):
            if context.location:
                location_value = list(context.location.values())[0] if context.location else None
                location_type = list(context.location.keys())[0] if context.location else None
                logger.info(f"♻️ Using location from context: {location_type}={location_value}")
        
        # Apply logic for chart type
        if not chart_type_value:
            chart_type_value = context.chart_type
            if chart_type_value:
                logger.info(f"♻️ Using chart type from context: {chart_type_value}")
        
        # Construct final message with enhanced context
        if indicator_value:
            user_message += f" (indicator: {indicator_value}"
            if year_value:
                user_message += f", year: {year_value}"
            if month_value:
                user_message += f", month: {month_value}"
            if location_type and location_value:
                user_message += f", {location_type}: {location_value}"
            if chart_type_value:
                user_message += f", chart: {chart_type_value}"
            user_message += ")"

        logger.info(f"Final user message: {user_message}")
        
        update_status("Checking priorities...")
        
        # PRIORITY 0: Check if awaiting confirmation
        if session.metadata.get('collecting_context', {}).get('awaiting_confirmation'):
            result = await handle_confirmation(session, user_message, orchestrator, program_ids)
            store_result(session, result)
            return
        
        # PRIORITY 1: Check if collecting context
        if session.metadata.get('collecting_context'):
            result = await handle_context_collection(session, user_message, orchestrator, program_ids)
            store_result(session, result)
            return
        
        # PRIORITY 2: Check if responding to data suggestion
        if session.metadata.get('last_discovery'):
            result = await handle_suggested_alternative(
                session, user_message, orchestrator, program_ids, 
                location_type, location_value
            )
            store_result(session, result)
            return
        
        # PRIORITY 3: Check if awaiting clarification
        if session.is_awaiting_clarification() and session.get_clarification_options():
            result = await handle_clarification_response(session, user_message, orchestrator)
            store_result(session, result)
            return
        elif session.is_awaiting_clarification():
            session.clear_clarification()
        
        update_status("Extracting intent...")
        
        intent = orchestrator.extract_intent(
            user_message=user_message,
            conversation_history=session.get_conversation_for_llm()
        )
        
        logger.info(f"🎯 Extracted intent: {intent.get('intent')}")
        intent_type = intent.get("intent", "UNCLEAR")
        sentiment = intent.get("sentiment", "neutral")
        
        update_status(f"Processing {intent_type}...")
        
        # Handle negative feedback
        if intent_type == "NEGATIVE_FEEDBACK" or sentiment == "negative":
            result = await handle_negative_feedback(session, user_message, orchestrator, program_ids)
            store_result(session, result)
            return
        
        if intent_type == "GREETING":
            result = handle_greeting(session, user_message)
            store_result(session, result)
            return
        
        elif intent_type == "BROWSE_INDICATORS":
            result = await handle_browse_indicators(session, user_message, orchestrator, program_ids)
            store_result(session, result)
            return
        
        elif intent_type == "GENERAL_QUESTION":
            result = handle_general_question(session, user_message, orchestrator)
            store_result(session, result)
            return
        
        elif intent_type == "COMPARISON_QUERY":
            result = await handle_comparison_query(session, user_message, intent, orchestrator, program_ids)
            store_result(session, result)
            return
        
        elif intent_type == "DATA_QUERY":
            # Check if missing essential context
            missing_context = orchestrator.llm_tools.check_missing_context(
                user_query=user_message,
                conversation_history=session.get_conversation_for_llm(),
                extracted_intent=intent
            )
            
            if missing_context.get("needs_clarification"):
                logger.info(f"🤔 Missing context: {missing_context.get('missing_fields')}")
                result = await start_unified_context_collection(
                    session, user_message, intent, missing_context, orchestrator
                )
                store_result(session, result)
                return
            
            update_status("Executing data query...")
            
            # Execute query
            result = await handle_data_query(
                session, user_message, intent, orchestrator,
                program_ids=program_ids,
                year_override=year_override,
                location_type=location_type,
                location_value=location_value,
                month_value=month_value,
                chart_type_value=chart_type_value
            )
            store_result(session, result)
            return
        
        elif intent_type == "CLARIFICATION_RESPONSE":
            if session.is_awaiting_clarification() and session.get_clarification_options():
                result = await handle_clarification_response(session, user_message, orchestrator)
            else:
                result = await handle_data_query(
                    session, user_message, intent, orchestrator,
                    program_ids=program_ids,
                    year_override=year_override,
                    location_type=location_type_override or location_type,
                    location_value=location_override or location_value,
                    month_value=month_value,
                    chart_type_value=chart_type_value
                )
            store_result(session, result)
            return
        
        else:
            result = await handle_unclear_with_llm(session, user_message, orchestrator)
            store_result(session, result)
            return
    except Exception as e:
        logger.error(f"❌ Processing error: {e}", exc_info=True)
        
        # Store error result
        processing_request = session.metadata.get('processing_request', {})
        processing_request['status'] = 'error'
        processing_request['current_step'] = f'Error: {str(e)}'
        processing_request['result'] = {
            'response': "I encountered an error. Could you rephrase?",
            'session_id': session_id,
            'requires_clarification': False
        }
        session.metadata['processing_request'] = processing_request
        session_service.save_session(session)


def store_result(session, result: ChatResponse):
    """Helper function to store the result in session metadata"""
    processing_request = session.metadata.get('processing_request', {})
    processing_request['status'] = 'completed'
    processing_request['current_step'] = 'Processing finished, Displaying results'
    processing_request['result'] = result.dict()
    session.metadata['processing_request'] = processing_request
    session_service.save_session(session)
    logger.info(f"✅ Result stored for session: {session.session_id}")
# ============================================================================
# NEW CONVERSATIONAL CONTEXT COLLECTION HANDLERS
# ============================================================================

async def start_unified_context_collection(
    session,
    original_query: str,
    intent: Dict[str, Any],
    missing_context: Dict[str, Any],
    orchestrator: MCPOrchestrator
) -> ChatResponse:
    """
    Ask for missing information in a natural, conversational way
    """
    
    logger.info(f"🗣️ Starting unified context collection")
    
    context = session.get_persistent_context()
    missing_fields = missing_context.get("missing_fields", [])
    
    # Determine what's truly missing
    needs_indicator = "indicator" in missing_fields and len(context.indicator_keys) == 0
    needs_year = "year" in missing_fields and context.year is None
    needs_location = "location" in missing_fields and context.location is None
    
    # Extract what we know from the query
    indicators_from_intent = intent.get('indicators', [])
    if indicators_from_intent and len(indicators_from_intent) > 0:
        # Store indicator names in context for later use
        session.context.update_indicators(
            keys=[],  # We don't have keys yet
            names=indicators_from_intent
        )
        logger.info(f"📝 Stored indicator names in context: {indicators_from_intent}")
    locations_from_intent = intent.get('locations', {})
    
    # Build natural question based on what's missing
    question = ""
    
    # Case 1: Only year is missing (most common)
    if not needs_indicator and needs_year and not needs_location:
        # We have indicator and location, just need year
        indicator_name = context.indicator_names[0] if context.indicator_names else "this data"
        location_name = list(context.location.values())[0] if context.location else "Nigeria"
        
        question = f"Are you looking for {indicator_name} in {location_name} for any particular year?"
    
    # Case 2: Only location is missing
    elif not needs_indicator and not needs_year and needs_location:
        indicator_name = context.indicator_names[0] if context.indicator_names else "this data"
        year_value = context.year if context.year else "all years"
        
        question = f"Which location would you like to see {indicator_name} for in {year_value}?"
    
    # Case 3: Year and location missing
    elif not needs_indicator and needs_year and needs_location:
        indicator_name = context.indicator_names[0] if context.indicator_names else "this data"
        
        question = f"Which year and location would you like for {indicator_name}? You can say something like '2024 for Lagos' or 'all years for Nigeria'."
    
    # Case 4: Only indicator missing (rare)
    elif needs_indicator and not needs_year and not needs_location:
        location_name = list(context.location.values())[0] if context.location else "Nigeria"
        year_value = context.year if context.year else "all years"
        
        question = f"What specific health indicator are you interested in for {location_name} in {year_value}?"
    
    # Case 5: Everything missing
    elif needs_indicator and needs_year and needs_location:
        question = "What health indicator would you like to see, and for which year and location?"
    
    # Case 6: Indicator and year missing
    elif needs_indicator and needs_year and not needs_location:
        location_name = list(context.location.values())[0] if context.location else "Nigeria"
        
        question = f"What health indicator and year would you like for {location_name}?"
    
    # Case 7: Indicator and location missing
    elif needs_indicator and not needs_year and needs_location:
        year_value = context.year if context.year else "all years"
        
        question = f"What health indicator and location would you like for {year_value}?"
    
    # If no question needed, proceed with query
    if not question:
        logger.info("✅ All context available, proceeding with query")
        return await handle_data_query(
            session=session,
            user_message=original_query,
            intent=intent,
            orchestrator=orchestrator
        )
    
    # Initialize collection state
    session.metadata['collecting_context'] = {
        "original_query": original_query,
        "original_intent": intent,
        "needs_indicator": needs_indicator,
        "needs_year": needs_year,
        "needs_location": needs_location,
        "collected": {},
        "retry_count": 0,
        "unified_question": True
    }
    
    session.add_message("assistant", question)
    session_service.save_session(session)
    
    return ChatResponse(
        response=question,
        session_id=session.session_id,
        requires_clarification=True,
        context=context.to_dict(),
        metadata={
            "collecting_context": True,
            "unified_question": True,
            "needs": {
                "indicator": needs_indicator,
                "year": needs_year,
                "location": needs_location
            }
        }
    )

async def start_context_collection(
    session,
    original_query: str,
    intent: Dict[str, Any],
    missing_context: Dict[str, Any],
    orchestrator: MCPOrchestrator
) -> ChatResponse:
    """
    Start collecting missing context conversationally
    NOW HANDLES: Combined year+location questions + RETRY TRACKING + COMPLETE FIELD COLLECTION
    """
    
    logger.info(f"🗣️ Starting context collection for: {missing_context.get('missing_fields')}")
    
    missing_fields = missing_context.get("missing_fields", [])
    primary_missing = missing_context.get("primary_missing")
    is_combined = missing_context.get("combined_question", False)
    
    # ✅ CRITICAL FIX: Ensure we're tracking ALL missing fields, not just the first one
    # The field_sequence should contain the complete list of what we need to ask
    if not missing_fields or len(missing_fields) == 0:
        logger.warning("⚠️ No missing fields provided, but context collection was triggered")
        missing_fields = [primary_missing] if primary_missing else []
    
    logger.info(f"📋 Will collect fields in order: {missing_fields}")
    
    # Initialize context collection state with retry tracking
    session.metadata['collecting_context'] = {
        "original_query": original_query,
        "original_intent": intent,
        "missing_fields": missing_fields,  # Complete list of fields to collect
        "collected": {},
        "current_field": primary_missing,
        "field_sequence": missing_fields,
        "combined_question": is_combined,
        "retry_count": 0,
        "field_retry_count": 0
    }
    
    # Get the clarification question
    question = missing_context.get("clarification_question")
    
    session.add_message("assistant", question)
    session_service.save_session(session)
    
    return ChatResponse(
        response=question,
        session_id=session.session_id,
        requires_clarification=True,
        metadata={
            "collecting_context": True,
            "current_field": primary_missing,
            "remaining_fields": missing_fields,
            "combined_question": is_combined,
            "retry_count": 0
        }
    )


async def handle_context_collection(
    session,
    user_message: str,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None
) -> ChatResponse:
    """
    Parse user's response dynamically and update context
    """
    
    collection_state = session.metadata.get('collecting_context')
    
    if not collection_state:
        session.metadata.pop('collecting_context', None)
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(
            session, user_message, intent, orchestrator, 
            program_ids=program_ids
        )
    
    needs_indicator = collection_state.get('needs_indicator', False)
    needs_year = collection_state.get('needs_year', False)
    needs_location = collection_state.get('needs_location', False)
    
    # Initialize collected from state or empty
    collected = collection_state.get('collected', {})
    
    logger.info(f"📝 Parsing response: '{user_message}'")
    logger.info(f"📋 Needs: indicator={needs_indicator}, year={needs_year}, location={needs_location}")
    
    # Use LLM to extract ALL possible fields from response
    system_prompt = """Extract health data information from user's response.

Be VERY flexible and understanding:
- "malaria cases" → indicator: "malaria cases"
- "2024" or "2025" → year: 2024/2025
- "all years" or "all" or "any" → year: null (means all years)
- "Lagos" or any location → location: "Lagos"
- "Nigeria" or nothing → location: "Nigeria"

Return JSON:
{
    "indicator": "extracted indicator or null",
    "year": number or null,
    "location": "location name or null",
    "location_type": "country|province|district|ward|facility or null",
    "wants_all_years": true/false,
    "confidence": "high|medium|low"
}"""

    prompt = f"""User Response: "{user_message}"

Previous context needs: indicator={needs_indicator}, year={needs_year}, location={needs_location}

Extract any health data fields mentioned:"""

    try:
        response = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            response_format={"type": "json_object"},
            temperature=0.1
        )
        
        extracted = json.loads(response)
        logger.info(f"🔍 Extracted: {extracted}")
        
        # Update context based on what was extracted
        context = session.get_persistent_context()
        
        # Handle indicator if provided
        if extracted.get('indicator') and needs_indicator:
            collected['indicator'] = extracted['indicator']
            # CRITICAL FIX: Also update the session context with indicator name
            session.context.update_indicators(keys=[], names=[extracted['indicator']])
            logger.info(f"✅ Got indicator: {extracted['indicator']}")
        
        # Handle year if provided
        if needs_year:
            if extracted.get('year'):
                collected['year'] = extracted['year']
                session.update_persistent_context(year=extracted['year'])
                logger.info(f"✅ Got year: {extracted['year']}")
            elif extracted.get('wants_all_years') or user_message.lower().strip() in ['all', 'all years', 'any', "doesn't matter"]:
                collected['year'] = 'all years'
                session.update_persistent_context(year=None)
                logger.info(f"✅ Got year: all years")
        
        # Handle location if provided
        if needs_location:
            if extracted.get('location'):
                collected['location'] = extracted['location']
                loc_type = extracted.get('location_type', 'province' if extracted['location'] != 'Nigeria' else 'country')
                session.update_persistent_context(location={loc_type: extracted['location']})
                logger.info(f"✅ Got location: {extracted['location']}")
            elif not extracted.get('location') and (needs_year and collected.get('year')):
                # Default to Nigeria if they provided year but not location
                collected['location'] = 'Nigeria'
                session.update_persistent_context(location={'country': 'Nigeria'})
                logger.info(f"✅ Defaulting location to Nigeria")
        
        # Update collection state
        collection_state['collected'] = collected
        
        # Check what's still missing
        still_missing = []
        if needs_indicator and not collected.get('indicator') and not context.indicator_names:
            still_missing.append("indicator")
        if needs_year and not collected.get('year') and context.year is None:
            still_missing.append("year")
        if needs_location and not collected.get('location') and not context.location:
            still_missing.append("location")
        
        logger.info(f"📊 Still missing: {still_missing}")
        
        # If still missing critical info, ask again more specifically
        if still_missing:
            # Build specific follow-up question
            if "indicator" in still_missing:
                question = "What specific health indicator are you interested in? For example, malaria cases, HIV tests, or TB deaths."
            elif "year" in still_missing:
                question = "Which year would you like? You can say a specific year like 2024, or 'all years' for historical data."
            elif "location" in still_missing:
                question = "Which location? You can specify a state like Lagos, or say 'Nigeria' for country-level data."
            else:
                question = f"Could you please specify: {', '.join(still_missing)}?"
            
            # Increment retry count
            retry_count = collection_state.get('retry_count', 0) + 1
            if retry_count >= 3:
                # After 3 tries, apply defaults
                if needs_year and not collected.get('year'):
                    collected['year'] = 'all years'
                    session.update_persistent_context(year=None)
                if needs_location and not collected.get('location'):
                    collected['location'] = 'Nigeria'
                    session.update_persistent_context(location={'country': 'Nigeria'})
                
                # If we have indicator now (from collected OR context), proceed
                if collected.get('indicator') or context.indicator_names:
                    logger.info("✅ Applying defaults after retries, proceeding with query")
                    still_missing = []
                else:
                    question = "I need to know what health indicator you're looking for. Could you specify something like 'malaria cases' or 'HIV tests'?"
            
            collection_state['retry_count'] = retry_count
            session.metadata['collecting_context'] = collection_state
            
            if still_missing:
                session.add_message("assistant", question)
                session_service.save_session(session)
                
                return ChatResponse(
                    response=question,
                    session_id=session.session_id,
                    requires_clarification=True,
                    context=context.to_dict()
                )
        
        # If user only provided indicator, confirm with defaults
        if collected.get('indicator') and not collected.get('year') and not collected.get('location'):
            year_text = 'all years'
            location_text = 'Nigeria'
            
            # Apply defaults
            session.update_persistent_context(year=None)
            session.update_persistent_context(location={'country': 'Nigeria'})
            
            confirmation_text = f"Should I show you {collected['indicator']} for {year_text} in {location_text}?"
            
            collection_state['awaiting_confirmation'] = True
            collection_state['collected'] = collected
            session.metadata['collecting_context'] = collection_state
            
            session.add_message("assistant", confirmation_text)
            session_service.save_session(session)
            
            return ChatResponse(
                response=confirmation_text,
                session_id=session.session_id,
                requires_clarification=True,
                context=context.to_dict(),
                metadata={"awaiting_confirmation": True}
            )
        
        # All collected - execute query
        logger.info(f"✅ All information collected: {collected}")
        
        # Clear collection state
        session.metadata.pop('collecting_context', None)
        
        # CRITICAL FIX: Properly resolve indicator from collected OR context
        indicator_to_use = None
        if collected.get('indicator'):
            indicator_to_use = collected.get('indicator')
            logger.info(f"📊 Using indicator from collection: {indicator_to_use}")
        elif context.indicator_names and len(context.indicator_names) > 0:
            indicator_to_use = context.indicator_names[0]
            logger.info(f"♻️ Using indicator from context: {indicator_to_use}")
        
        # Safety check - this should never happen, but handle gracefully
        if not indicator_to_use:
            logger.error(f"❌ No indicator available after collection!")
            error_text = "I seem to have lost track of what indicator you wanted. Could you ask your question again?"
            session.add_message("assistant", error_text)
            session_service.save_session(session)
            return ChatResponse(
                response=error_text,
                session_id=session.session_id,
                requires_clarification=False,
                context=context.to_dict()
            )
        
        # Build intent for query with resolved indicator
        complete_intent = {
            "intent": "DATA_QUERY",
            "indicators": [indicator_to_use],
            "locations": context.location or {"country": "Nigeria"},
            "time_period": {"year": context.year} if context.year else {}
        }
        
        # Build readable query string
        year_text = context.year if context.year else 'all years'
        location_text = list(context.location.values())[0] if context.location else 'Nigeria'
        complete_query = f"Show {indicator_to_use} for {year_text} in {location_text}"
        
        logger.info(f"🚀 Executing complete query: {complete_query}")
        
        return await handle_data_query(
            session=session,
            user_message=complete_query,
            intent=complete_intent,
            orchestrator=orchestrator,
            program_ids=program_ids
        )
    
    except Exception as e:
        logger.error(f"Context collection error: {e}", exc_info=True)
        
        # More intelligent fallback
        context = session.get_persistent_context()
        retry_count = collection_state.get('retry_count', 0)
        collection_state['retry_count'] = retry_count + 1
        session.metadata['collecting_context'] = collection_state
        
        if retry_count >= 2:
            # After 2 retries, check if we have enough from context to proceed
            if context.indicator_names:
                # We have indicator in context, apply defaults and proceed
                logger.info("⚠️ Error in collection, but have context - applying defaults and proceeding")
                
                if needs_year:
                    session.update_persistent_context(year=None)
                if needs_location:
                    session.update_persistent_context(location={'country': 'Nigeria'})
                
                session.metadata.pop('collecting_context', None)
                
                complete_intent = {
                    "intent": "DATA_QUERY",
                    "indicators": context.indicator_names,
                    "locations": context.location or {"country": "Nigeria"},
                    "time_period": {"year": context.year} if context.year else {}
                }
                
                year_text = context.year if context.year else 'all years'
                location_text = list(context.location.values())[0] if context.location else 'Nigeria'
                complete_query = f"Show {context.indicator_names[0]} for {year_text} in {location_text}"
                
                return await handle_data_query(
                    session=session,
                    user_message=complete_query,
                    intent=complete_intent,
                    orchestrator=orchestrator,
                    program_ids=program_ids
                )
            else:
                retry_text = "I'm having trouble understanding. Could you start over with your complete question? For example: 'Show malaria cases in Lagos for 2024'"
        else:
            retry_text = "I didn't quite understand. Could you tell me what health data you're looking for and for which year?"
        
        session.add_message("assistant", retry_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=retry_text,
            session_id=session.session_id,
            requires_clarification=True,
            context=session.get_persistent_context().to_dict()
        )
def generate_next_question(
    field: str,
    collected_so_far: Dict[str, str],
    orchestrator: MCPOrchestrator
) -> str:
    """
    Generate the next clarification question based on what's been collected
    """
    
    if field == "disease":
        return "What disease or health condition are you interested in? (e.g., malaria, HIV, TB, COVID-19)"
    
    elif field == "year_and_location":
        disease = collected_so_far.get('disease', 'this indicator')
        return f"Which year and location for **{disease}**? (e.g., '2024 in Lagos' or '2023 in Kano', or 'all years in all locations')"
    
    elif field == "year":
        disease = collected_so_far.get('disease', 'this indicator')
        return f"Which year would you like data for **{disease}**? (e.g., 2023, 2024, or 'all years' for trends)"
    
    elif field == "location":
        disease = collected_so_far.get('disease', 'this indicator')
        year = collected_so_far.get('year', '')
        
        if year:
            return f"Which location for **{disease}** in **{year}**? (e.g., Lagos, Kano, or 'all locations')"
        else:
            return f"Which location for **{disease}**? (e.g., Lagos, Kano, or 'all locations')"
    
    else:
        return f"Please specify the {field}."



def generate_next_question(
    field: str,
    collected_so_far: Dict[str, str],
    orchestrator: MCPOrchestrator
) -> str:
    """
    Generate the next clarification question based on what's been collected
    """
    
    if field == "disease":
        return "What disease or health condition are you interested in? (e.g., malaria, HIV, TB, COVID-19)"
    
    elif field == "year_and_location":
        disease = collected_so_far.get('disease', 'this indicator')
        return f"Which year and location for **{disease}**? (e.g., '2024 in Lagos' or '2023 in Kano', or 'all years in all locations')"
    
    elif field == "year":
        disease = collected_so_far.get('disease', 'this indicator')
        return f"Which year would you like data for **{disease}**? (e.g., 2023, 2024, or 'all years' for trends)"
    
    elif field == "location":
        disease = collected_so_far.get('disease', 'this indicator')
        year = collected_so_far.get('year', '')
        
        if year:
            return f"Which location for **{disease}** in **{year}**? (e.g., Lagos, Kano, or 'all locations')"
        else:
            return f"Which location for **{disease}**? (e.g., Lagos, Kano, or 'all locations')"
    
    else:
        return f"Please specify the {field}."


def handle_greeting(session, user_message: str = None) -> ChatResponse:
    """Handle greetings and farewells/thanks."""
    import random
    greetings = [
        "Hello! I'm Kemi, your healthcare data assistant specializing in HIV data. What would you like to know?",
        "Hi there! I can help you explore health indicators. What interests you?",
        "Hey! Ready to help with healthcare data. Ask me anything!"
    ]
    farewells = [
        "You're welcome — glad I could help! If you need anything else, I'm here.",
        "Happy to help! Take care and feel free to ask if you need more data.",
        "You're welcome! If you have more questions later, just say hi."
    ]

    response_text = None

    if user_message:
        lowered = user_message.lower()
        thank_keywords = ["thank", "thanks", "thank you", "ty", "thx"]
        bye_keywords = ["bye", "goodbye", "see you", "farewell", "merci", "au revoir", "salut", "adiós", "gracias", "hasta luego", "nagode", "daalụ", "ka ọ dị", "nụ ọma", "sai anjima", "lafiya", "odabo", "ese"]

        if any(k in lowered for k in thank_keywords) or any(k in lowered for k in bye_keywords):
            response_text = random.choice(farewells)

    if not response_text:
        response_text = random.choice(greetings)

    session.add_message("assistant", response_text)
    session_service.save_session(session)

    return ChatResponse(
        response=response_text,
        session_id=session.session_id,
        requires_clarification=False
    )


def handle_general_question(session, user_message: str, orchestrator: MCPOrchestrator) -> ChatResponse:
    """Handle conversational questions"""
    
    try:
        recent_history = session.get_conversation_for_llm()
        
        system_prompt = """You are a Kemmi healthcare analytics assistant On HIV and related health disease.
        
Answer conversational questions based on the conversation history.
Be warm and helpful. Do NOT provide data analysis unless explicitly requested. Mention Sources and urls , DO not Answer Outside of HIV Domain"""
        
        context_text = "\n".join([
            f"{msg['role'].upper()}: {msg['content']}" 
            for msg in recent_history[-8:]
        ])
        
        prompt = f"""Recent Conversation:
{context_text}

User's Question: "{user_message}"

Provide a helpful response:"""
        
        response_text = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.4
        )
        
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    
    except Exception as e:
        logger.error(f"General question error: {e}")
        return handle_unclear(session)


async def handle_unclear_with_llm(session, user_message: str, orchestrator: MCPOrchestrator) -> ChatResponse:
    """Handle unclear queries with LLM guidance"""
    
    system_prompt = """You are a helpful healthcare data assistant. The user's query is unclear.

Guide them toward a clear query with examples."""
    
    recent_history = session.get_conversation_for_llm()
    context_text = "\n".join([f"{msg['role'].upper()}: {msg['content']}" for msg in recent_history[-4:]])
    
    prompt = f"""Recent Conversation:
{context_text}

User's Unclear Message: "{user_message}"

Generate a helpful response that:
1. Acknowledges their message
2. Suggests what they might be asking
3. Provides clear examples
4. Asks for clarification"""
    
    try:
        response_text = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.3
        )
        
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    except Exception as e:
        logger.error(f"Unclear handling error: {e}")
        return handle_unclear(session)


def handle_unclear(session) -> ChatResponse:
    """Fallback for unclear queries"""
    
    response_text = """I'm not sure what you're asking for.

I can help with:
- Health indicator data (e.g., "malaria cases in Lagos")
- Trends and comparisons (e.g., "show HIV testing by year")
- Program statistics (e.g., "vaccination coverage in 2023")

Could you try asking differently?"""
    
    session.add_message("assistant", response_text)
    session_service.save_session(session)
    
    return ChatResponse(
        response=response_text,
        session_id=session.session_id,
        requires_clarification=False
    )


async def handle_data_query(
    session,
    user_message: str,
    intent: dict,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None,
    year_override: Optional[int] = None,
    location_type: Optional[str] = None,
    location_value: Optional[str] = None,
    month_value: Optional[List[str]] = None,  # CHANGED: Now a list
    chart_type_value: Optional[str] = None
) -> ChatResponse:
    """Handle data queries with flexible location support"""
    
    import time
    start_time = time.time()
    
    try:
        logger.info(f"🚀 Starting data query: '{user_message}'")
        
        # Get corrected query and spelling corrections
        corrected_query = str(intent.get("corrected_query"))+user_message
        spelling_corrections = intent.get("spelling_corrections", {})
        
        if spelling_corrections:
            logger.info(f"🔧 Applied spelling corrections: {spelling_corrections}")
        
        # Extract parameters
        indicator_terms = intent.get("indicators", [])
        
        # Build location_dict from override OR intent
        if location_type and location_value:
            # Override provided
            location_dict = {location_type.lower(): location_value}
            logger.info(f"📍 Using location override: {location_type}={location_value}")
        else:
            # Use from intent
            location_dict = intent.get("locations", {}) or {}

        time_period = intent.get("time_period", {}) or {}
        aggregation = intent.get("aggregation")
        reference_previous = intent.get("reference_previous", False)
        
        logger.info(f"🔍 Query params: indicators={indicator_terms}, locations={location_dict}, time={time_period}")
        
        # Apply year override
        if year_override:
            time_period["year"] = year_override
            logger.info(f"🔧 Year override: {year_override}")
        
        # Get program_ids from session if not provided
        if not program_ids and session.metadata.get('program_ids'):
            program_ids = session.metadata['program_ids']
            logger.info(f"📋 Using program_ids from session: {program_ids}")
        
        # Merge with previous context
        previous_context = {}#session.get_last_query_context()
        
        # Handle context-aware queries
        if reference_previous and not indicator_terms and previous_context:
            logger.info("♻️ Context-aware query - using previous indicator")
            indicator_terms = []
            
            if previous_context.get("time_period"):
                time_period = {**previous_context.get("time_period", {}), **time_period}
            
            if not location_dict and previous_context.get("locations"):
                location_dict = previous_context.get("locations", {})
        else:
            if not time_period and previous_context:
                time_period = previous_context.get("time_period", {}) or {}
            elif previous_context and previous_context.get("time_period"):
                time_period = {**previous_context.get("time_period", {}), **time_period}
        
        if time_period is None:
            time_period = {}
        
        # Resolve locations using flexible resolution
        if location_dict or (previous_context and previous_context.get("locations")):
            merged_locations = {
                **(previous_context.get("locations", {}) if previous_context else {}),
                **location_dict
            }
            locations = orchestrator.resolve_locations(merged_locations)
        else:
            locations = {}
        
        logger.info(f"📍 Resolved locations: {locations}")  
        
        # ================================================================
        # RESOLVE INDICATORS (With corrected spelling)
        # ================================================================
        
        if (not indicator_terms or reference_previous) and previous_context and previous_context.get("indicators"):
            indicator_keys = previous_context["indicators"]
            clarification_needed = None
            logger.info(f"♻️ Reusing indicators: {indicator_keys}")
        else:
            logger.info(f"🔍 Resolving indicators: terms={indicator_terms}, program_ids={program_ids}")
            
            result = orchestrator.resolve_indicators(
                search_terms=indicator_terms,
                user_query=user_message,  # Use corrected query
                conversation_history=session.get_conversation_for_llm(),
                year=time_period.get("year") or time_period.get("start_year"),
                locations=locations, 
                program_ids=program_ids
            )
            
            indicator_keys = result.get("selected_keys")
            clarification_needed = result.get("clarification_needed")
            
            logger.info(f"🎯 Resolution result: keys={indicator_keys}, clarification={bool(clarification_needed)}")
        
        # Handle clarification
        if clarification_needed and not indicator_keys:
            if isinstance(clarification_needed, list) and len(clarification_needed) > 0:

                if len(clarification_needed) == 1:
                    selected = clarification_needed[0]
                    indicator_keys = [selected["indicator_key"]]
                    logger.info("✅ Only one indicator match found — auto-selected.")
                
                else:
                    # ✅ Multiple matches → request clarification
                    logger.info(f"❓ Requesting clarification for {len(clarification_needed)} options")
                    return await request_clarification(
                        session, user_message, clarification_needed, orchestrator
                    )            
            else:
                logger.warning(f"⚠️ Invalid clarification: {clarification_needed}")
                indicator_keys = None
        
        # ================================================================
        # AGGRESSIVE FALLBACK: NEVER ACCEPT "NO INDICATORS FOUND"
        # ================================================================
        if not indicator_keys:
            logger.warning(f"❌ No indicators found - starting aggressive fallback")
            
            # FALLBACK 1: Remove year filter
            if time_period.get("year") or time_period.get("start_year"):
                logger.info("🔄 Fallback 1: Removing year filter")
                
                fallback_result = orchestrator.resolve_indicators(
        search_terms=indicator_terms,
        user_query=user_message,
        conversation_history=session.get_conversation_for_llm(),
        year=None,
        locations=locations,  # Changed from province=locations.get("province")
        program_ids=program_ids
    )
                
                indicator_keys = fallback_result.get("selected_keys")
                clarification_needed = fallback_result.get("clarification_needed")
                
                if indicator_keys or (clarification_needed and len(clarification_needed) > 0):
                    logger.info("✅ Fallback 1 SUCCESS")
                    
                    if clarification_needed and not indicator_keys:

                        if len(clarification_needed) == 1:
                            selected = clarification_needed[0]
                            indicator_keys = [selected["indicator_key"]]
                            logger.info("✅ Only one fallback match — auto-selected.")
                            
                        else:
                            # ✅ Multiple options → request clarification
                            return await request_clarification(
                            session, user_message, clarification_needed, orchestrator
                            )
                else:
                    indicator_keys = None
            
            # FALLBACK 2: Remove location filter
            if not indicator_keys and locations.get("province"):
                logger.info("🔄 Fallback 2: Removing location filter")
                
                fallback_result = orchestrator.resolve_indicators(
        search_terms=indicator_terms,
        user_query=user_message,
        conversation_history=session.get_conversation_for_llm(),
        year=None,
        locations=None,  # Changed from province=None
        program_ids=program_ids
    )
                indicator_keys = fallback_result.get("selected_keys")
                clarification_needed = fallback_result.get("clarification_needed")
                
                if indicator_keys or (clarification_needed and len(clarification_needed) > 0):
                    logger.info("✅ Fallback 2 SUCCESS")
                    
                    if clarification_needed and not indicator_keys:
                            
                            if len(clarification_needed) == 1:
                                selected = clarification_needed[0]
                                indicator_keys = [selected["indicator_key"]]
                            
                            else:

                                # ✅ More than 1 → request clarification
                                return await request_clarification(
                                    session, user_message, clarification_needed, orchestrator
                                )
                else:
                    indicator_keys = None
                
            # FALLBACK 3: Remove program filter (notify user)
            if not indicator_keys and program_ids:
                logger.info("🔄 Fallback 3: Removing program filter")
                
                fallback_result = orchestrator.resolve_indicators(
        search_terms=indicator_terms,
        user_query=user_message,
        conversation_history=session.get_conversation_for_llm(),
        year=None,
        locations=None,  # Changed from province=None
        program_ids=None
    )
                
                fallback_keys = fallback_result.get("selected_keys")
                fallback_clarification = fallback_result.get("clarification_needed")
                
                if fallback_keys or (fallback_clarification and len(fallback_clarification) > 0):
                    logger.info("✅ Fallback 3 SUCCESS - found in other programs")
                    
                    from services.neo4j_service import Neo4jService
                    neo4j = Neo4jService()
                    
                    try:
                        programs = neo4j.get_program_info(program_ids)
                        program_names = ', '.join([p['program_name'] for p in programs])
                    except:
                        program_names = f"selected programs"
                    
                    count = len(fallback_clarification) if fallback_clarification else 1
                    
                    response_text = f"""I found **{count} indicator(s)** matching your query!

However, they're not in **{program_names}**.

Would you like to:
1. **See these {count} indicator(s)** (from other programs)
2. Browse available indicators in **{program_names}**
3. Rephrase your question

Type 1, 2, or 3, or just tell me what you'd prefer!"""
                    
                    # Store cross-program options
                    session.metadata['cross_program_options'] = {
                        "options": fallback_clarification if fallback_clarification else [{"indicator_key": k} for k in fallback_keys],
                        "keys": fallback_keys,
                        "original_programs": program_ids,
                        "program_names": program_names
                    }
                    
                    session.add_message("assistant", response_text)
                    session_service.save_session(session)
                    
                    return ChatResponse(
                        response=response_text,
                        session_id=session.session_id,
                        requires_clarification=False
                    )
            
            # FALLBACK 4: Use LLM to find similar indicators
            if not indicator_keys:
                logger.info("🔄 Fallback 4: LLM finding similar indicators")
                
                from services.neo4j_service import Neo4jService
                neo4j = Neo4jService()
                
                # Get popular indicators
                if program_ids:
                    popular_query = """
                    MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
                    WHERE i.program_id IN $program_ids
                      AND m.indicator_value IS NOT NULL
                    WITH i, count(m) as data_count
                    ORDER BY data_count DESC
                    LIMIT 20
                    RETURN i.indicator_key as indicator_key,
                           i.indicator_name as indicator_name,
                           i.program_id as program_id,
                           data_count
                    """
                else:
                    popular_query = """
                    MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
                    WHERE m.indicator_value IS NOT NULL
                    WITH i, count(m) as data_count
                    ORDER BY data_count DESC
                    LIMIT 20
                    RETURN i.indicator_key as indicator_key,
                           i.indicator_name as indicator_name,
                           i.program_id as program_id,
                           data_count
                    """
                
                try:
                    params = {"program_ids": program_ids} if program_ids else {}
                    popular = neo4j.execute_query(popular_query, params)
                    
                    if popular and len(popular) > 0:
                        logger.info(f"📊 Found {len(popular)} popular indicators")
                        
                        # Use LLM to match
                        system_prompt = """You are an expert at matching health data queries to indicators.

Given a user query and available indicators, find the 3-5 MOST RELEVANT matches.

Return JSON:
{
    "matches": [indicator_key1, indicator_key2, ...],
    "reasoning": "These match because..."
}"""
                        
                        indicators_list = "\n".join([
                            f"- [{ind['indicator_key']}] {ind['indicator_name']}"
                            for ind in popular
                        ])
                        
                        prompt = f"""User Query: "{user_message}"

Available Indicators:
{indicators_list}

Find 3-5 closest matches:"""
                        
                        try:
                            import json as json_module
                            
                            llm_response = orchestrator.llm_tools.chat_with_groq(
                                prompt=prompt,
                                system_prompt=system_prompt,
                                response_format={"type": "json_object"},
                                temperature=0.3
                            )
                            
                            matches = json_module.loads(llm_response)
                            matched_keys = matches.get("matches", [])
                            
                            if matched_keys and len(matched_keys) > 0:
                                logger.info(f"✅ Fallback 4 SUCCESS - LLM matched {len(matched_keys)} indicators")
                                
                                # Build clarification options
                                clarification_options = []
                                for pop in popular:
                                    if pop['indicator_key'] in matched_keys:
                                        clarification_options.append({
                                            "index": len(clarification_options) + 1,
                                            "indicator_key": pop['indicator_key'],
                                            "indicator_name": pop['indicator_name'],
                                            "program_id": pop.get('program_id'),
                                            "score": 0.7
                                        })
                                
                                if clarification_options and len(clarification_options) > 0:
                                    response_text = f"""I couldn't find an exact match for "{user_message}", but here are **{len(clarification_options)} similar indicators**:

"""
                                    for opt in clarification_options:
                                        response_text += f"{opt['index']}. **{opt['indicator_name']}**\n"
                                    
                                    response_text += f"\n💡 {matches.get('reasoning', 'These indicators are related to your query.')}\n\n\n"
                                    response_text += "Choose by number (1-5) or name, or ask me something else!"
                                    
                                    session.set_clarification_options(clarification_options)
                                    session.set_original_query(user_message)
                                    session.add_message("assistant", response_text)
                                    session_service.save_session(session)
                                    
                                    return ChatResponse(
                                        response=response_text,
                                        session_id=session.session_id,
                                        requires_clarification=True,
                                        clarification_options=clarification_options,
                                        clarification_count=1
                                    )
                        
                        except Exception as e:
                            logger.error(f"LLM matching failed: {e}")
                
                except Exception as e:
                    logger.error(f"Popular indicators query failed: {e}")
            
            # ABSOLUTE LAST RESORT (should rarely reach here)
            if not indicator_keys:
                logger.error(f"🚨 ALL FALLBACKS FAILED for query: '{user_message}'")
                
                response_text = f"""I'm having trouble understanding what indicator you're looking for.

Could you try:
- Being more specific: "HIV positive test results"
- Using different terms: "malaria confirmed cases"
- Asking: "what HIV indicators are available?"
- Browsing: "show me all indicators"

What would you like to try?"""
                
                session.add_message("assistant", response_text)
                session_service.save_session(session)
                
                return ChatResponse(
                    response=response_text,
                    session_id=session.session_id,
                    requires_clarification=False
                )
        
        # ================================================================
        # INDICATORS FOUND - Continue with query execution
        # ================================================================
        logger.info(f"✅ Using indicators: {indicator_keys}")
        
        # Get indicator names for logging
        try:
            from services.neo4j_service import Neo4jService
            neo4j = Neo4jService()
            for key in indicator_keys:
                ind_info = neo4j.get_indicator_by_key(key)
                if ind_info:
                    logger.info(f"   📊 [{key}] {ind_info['indicator_name']}")
        except Exception as e:
            logger.debug(f"Could not fetch indicator names: {e}")
        
        # Build query context
        query_context = {
            "indicators": indicator_keys,
            "locations": locations,
            "time_period": time_period,
            "aggregation": aggregation or "sum",
            "program_ids": program_ids
        }
        
        # Execute query
        logger.info(f"🔍 Executing query... {locations}")
        
        results = orchestrator.execute_query(
            indicator_keys=indicator_keys,
            locations=locations,
            time_period=time_period,
            aggregation=aggregation
        )
        
        logger.info(f"📊 Query returned {results} results")
        
        # Handle no results with smart discovery
        if not results:
            return await handle_no_results_with_discovery(
                session, user_message, orchestrator,
                indicator_keys, time_period, locations, program_ids
            )
        
        # Format successful response
        response_text = orchestrator.format_response(
            data=results,
            query_context=query_context,
            user_query=user_message  # Use corrected query
        )
        chart_data = None
        try:
            chart_service = get_chart_service(orchestrator.llm_tools)
            chart_data = await chart_service.generate_chart_async(
                data=results,
                user_query=user_message,
                query_context=query_context
            )
            
            if chart_data:
                logger.info(f"📊 Chart generated: {chart_data.get('type')}")
        except Exception as e:
            logger.error(f"Chart generation failed (non-blocking): {e}")
        # ================================================================
                
        # Update session
        session.add_message("assistant", response_text)
        session.set_last_query_context(query_context)
        session.clear_clarification()
        session_service.save_session(session)
        
        total_time = time.time() - start_time
        logger.info(f"✅ TOTAL TIME: {total_time:.2f}s")
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False,
            chart=chart_data,  # ADD THIS LINE
            metadata={
                "result_count": len(results),
                "indicator_keys": indicator_keys,
                "program_ids": program_ids,
                "processing_time_ms": int(total_time * 1000),
                "spelling_corrections": spelling_corrections if spelling_corrections else None,
                "has_chart": chart_data is not None  # ADD THIS LINE
            }
        )

    except Exception as e:
        logger.error(f"❌ Data query error: {e}", exc_info=True)
        
        error_msg = "I encountered an error processing your query. Could you try rephrasing it?"
        
        session.add_message("assistant", error_msg)
        session_service.save_session(session)
        
        return ChatResponse(
            response=error_msg,
            session_id=session.session_id,
            requires_clarification=False
        )

async def handle_no_results_with_discovery(
    session, user_message, orchestrator,
    indicator_keys, time_period, locations, program_ids
) -> ChatResponse:
    """Handle no results by discovering available data"""
    
    logger.warning("⚠️ No results, trying smart discovery...")
    
    try:
        from services.smart_query_service import SmartQueryService
        from services.neo4j_service import Neo4jService
        
        neo4j_service = Neo4jService()
        smart_service = SmartQueryService(neo4j_service, orchestrator.llm_tools)
        
        discovery = smart_service.discover_available_data(
            indicator_keys=indicator_keys,
            requested_year=time_period.get("year") or time_period.get("start_year"),
            requested_location=locations.get("province"),
            program_ids=program_ids
        )
        
        if not discovery["has_data"]:
            response_text = """I couldn't find any data for this indicator.

Would you like to:
1. Try a different indicator
2. Check available programs
3. Browse indicators"""
            
            session.add_message("assistant", response_text)
            session_service.save_session(session)
            
            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False
            )
        
        # Build suggestion
        closest = discovery["closest_match"]
        
        neo4j = Neo4jService()
        indicator_info = neo4j.get_indicator_by_key(indicator_keys[0])
        indicator_name = indicator_info['indicator_name'] if indicator_info else "this indicator"
        
        suggestion_text = f"""I don't have data for **{indicator_name}** with your exact criteria"""
        
        if time_period.get("year"):
            suggestion_text += f" (year {time_period['year']}"
            if locations.get("province"):
                suggestion_text += f", {locations['province']}"
            suggestion_text += ")"
        
        suggestion_text += ".\n\n"
        
        if closest and closest.get("match_found"):
            suggestion_text += f"{closest['reasoning']}\n\n"
        
        suggestion_text += "**Available data:**\n"
        
        if discovery["available_years"]:
            years = ", ".join(map(str, discovery["available_years"][:5]))
            suggestion_text += f"• **Years**: {years}\n"
        
        if discovery["available_locations"]:
            locs = ", ".join(discovery["available_locations"][:5])
            suggestion_text += f"• **Locations**: {locs}\n"
        
        suggestion_text += f"\n**Would you like:**\n"
        
        if closest and closest.get("suggested_year"):
            suggestion_text += f"• Year **{closest['suggested_year']}**"
            if closest.get("suggested_location"):
                suggestion_text += f" in **{closest['suggested_location']}**"
            suggestion_text += "?\n"
        
        suggestion_text += f"• All available years?\n"
        suggestion_text += f"• A different location?\n\nJust let me know!"
        
        # Store discovery
        session.metadata['last_discovery'] = {
            "indicator_keys": indicator_keys,
            "available_years": discovery["available_years"],
            "available_locations": discovery["available_locations"],
            "suggested_year": closest.get("suggested_year") if closest else None,
            "suggested_location": closest.get("suggested_location") if closest else None
        }
        
        session.add_message("assistant", suggestion_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=suggestion_text,
            session_id=session.session_id,
            requires_clarification=False,
            metadata={
                "has_alternatives": True,
                "available_years": discovery["available_years"][:10],
                "suggested_year": closest.get("suggested_year") if closest else None
            }
        )
    
    except Exception as e:
        logger.error(f"Discovery failed: {e}", exc_info=True)
        
        response_text = "I couldn't find data for your query.\n\nTry a different year or location?"
        
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )


async def handle_suggested_alternative(
    session, user_message, orchestrator, program_ids,location_type,location_value
) -> ChatResponse:
    """Handle user response to data suggestions"""
    
    discovery = session.metadata.get('last_discovery')
    
    if not discovery:
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(
            session, user_message, intent, orchestrator, 
            program_ids=program_ids, 
            location_type=None, 
            location_value=None
        )
    
    # Use LLM to understand response
    system_prompt = """Analyze user's response to data availability suggestions.

Determine if they are:
1. ACCEPTING (yes, ok, sure, show me)
2. MODIFYING (different year/location)
3. NEW_QUESTION (new topic)

Return JSON:
{
    "action": "ACCEPT" | "MODIFY" | "NEW_QUESTION",
    "modifications": {"year": 2022},
    "reasoning": "explanation"
}"""
    
    discovery_summary = f"""Suggested: year={discovery.get('suggested_year')}, location={discovery.get('suggested_location')}
Available years: {discovery.get('available_years', [])[:5]}"""
    
    prompt = f"""{discovery_summary}

User Response: "{user_message}"

Analyze:"""
    
    try:
        response = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            response_format={"type": "json_object"},
            temperature=0.1
        )
        
        analysis = json.loads(response)
        action = analysis.get("action")
        
        if action == "ACCEPT":
            # Execute suggested query
            query_context = {
                "indicators": discovery['indicator_keys'],
                "locations": {"province": discovery.get('suggested_location')} if discovery.get('suggested_location') else {},
                "time_period": {"year": discovery.get('suggested_year')} if discovery.get('suggested_year') else {},
                "aggregation": "sum"
            }
            
            results = orchestrator.execute_query(
                indicator_keys=discovery['indicator_keys'],
                locations=query_context["locations"],
                time_period=query_context["time_period"],
                aggregation="sum"
            )
            
            if results:
                response_text = orchestrator.format_response(
                    data=results,
                    query_context=query_context,
                    user_query=f"Data for suggested alternative"
                )
                
                session.add_message("assistant", response_text)
                session.set_last_query_context(query_context)
                session.metadata.pop('last_discovery', None)
                session_service.save_session(session)
                
                return ChatResponse(
                    response=response_text,
                    session_id=session.session_id,
                    requires_clarification=False,
                    metadata={"result_count": len(results)}
                )
        
        # NEW_QUESTION or no results
        session.metadata.pop('last_discovery', None)
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(
            session, user_message, intent, orchestrator, 
            program_ids=program_ids, 
            location_type=None, 
            location_value=None
        )
    
    except Exception as e:
        logger.error(f"Alternative handling error: {e}")
        session.metadata.pop('last_discovery', None)
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(
            session, user_message, intent, orchestrator, 
            program_ids=program_ids, 
            location_type=None, 
            location_value=None
        )


async def handle_clarification_response(session, user_message, orchestrator) -> ChatResponse:
    """Handle clarification responses flexibly"""
    
    if not session.is_awaiting_clarification():
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(session, user_message, intent, orchestrator)
    
    options = session.get_clarification_options()
    
    if not options:
        session.clear_clarification()
        return handle_unclear(session)
    
    # Use LLM to understand choice
    system_prompt = """Analyze user's response to clarification options.

Determine if they chose:
1. NUMBER (1, 2, 3)
2. ORDINAL (first, second)
3. NAME_MATCH (indicator name)
4. NEW_QUESTION

Return JSON:
{
    "type": "NUMBER" | "NAME_MATCH" | "NEW_QUESTION",
    "choice_index": 0,
    "confidence": "high",
    "reasoning": "explanation"
}"""
    
    options_text = "\n".join([f"{opt['index']}. {opt['indicator_name']}" for opt in options])
    
    prompt = f"""Options:
{options_text}

User Response: "{user_message}"

Analyze:"""
    
    try:
        response = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            response_format={"type": "json_object"},
            temperature=0.0
        )
        
        analysis = json.loads(response)
        choice_type = analysis.get("type")
        choice_index = analysis.get("choice_index")
        
        if choice_type == "NEW_QUESTION":
            session.clear_clarification()
            intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
            return await handle_data_query(session, user_message, intent, orchestrator)
        
        if choice_index is not None and 0 <= choice_index < len(options):
            selected = options[choice_index]
            indicator_key = selected["indicator_key"]
            
            previous_context = session.get_last_query_context() or {}
            
            query_context = {
                "indicators": [indicator_key],
                "locations": previous_context.get("locations", {}),
                "time_period": previous_context.get("time_period", {}),
                "aggregation": previous_context.get("aggregation", "sum")
            }
            
            results = orchestrator.execute_query(
                indicator_keys=[indicator_key],
                locations=query_context["locations"],
                time_period=query_context["time_period"],
                aggregation=query_context["aggregation"]
            )
            
            if not results:
                response_text = f"Found **{selected['indicator_name']}**, but no data for your criteria.\n\nTry different filters?"
            else:
                response_text = orchestrator.format_response(
                    data=results,
                    query_context=query_context,
                    user_query=user_message
                )
            
            session.add_message("assistant", response_text)
            session.set_last_query_context(query_context)
            session.clear_clarification()
            session_service.save_session(session)
            
            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False,
                metadata={"result_count": len(results)} if results else None
            )
        
        # Couldn't understand - ask again
        if session.get_clarification_count() >= 3:
            session.clear_clarification()
            return handle_unclear(session)
        
        response_text = f"""I didn't understand. You can:

1. Type a number (1-{len(options)})
2. Type the indicator name
3. Ask a new question

Options:
"""
        for opt in options:
            response_text += f"\n{opt['index']}. {opt['indicator_name']}"
        
        session.increment_clarification_count()
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=True,
            clarification_options=options,
            clarification_count=session.get_clarification_count()
        )
    
    except Exception as e:
        logger.error(f"Clarification error: {e}")
        return handle_unclear(session)


async def handle_confirmation(
    session,
    user_message: str,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None
) -> ChatResponse:
    """Handle user confirmation response"""
    
    collection_state = session.metadata.get('collecting_context', {})
    collected = collection_state.get('collected', {})  # Add this line
    
    # Check if user confirms or modifies
    user_lower = user_message.lower().strip()
    
    if user_lower in ['yes', 'y', 'ok', 'sure', 'proceed', 'go ahead']:
        # User confirmed - execute query
        logger.info("✅ User confirmed, executing query with defaults")
        
        # Clear collection state
        session.metadata.pop('collecting_context', None)
        
        # Build complete query using context
        context = session.get_persistent_context()
        complete_intent = {
            "intent": "DATA_QUERY",
            "indicators": [collected.get('indicator')] if collected.get('indicator') else context.indicator_names,
            "locations": context.location or {"country": "Nigeria"},
            "time_period": {"year": context.year} if context.year else {}
        }
        
        return await handle_data_query(
            session=session,
            user_message=collection_state.get('original_query', user_message),
            intent=complete_intent,
            orchestrator=orchestrator,
            program_ids=program_ids
        )
    elif user_lower in ['no', 'n', 'change', 'modify']:
        # Ask what to modify
        response_text = "What would you like to change? You can specify a different year, location, or both."
        
        collection_state['awaiting_modification'] = True
        session.metadata['collecting_context'] = collection_state
        
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=True
        )
    
    else:
        # Try to parse as modification
        return await handle_context_collection(
            session, user_message, orchestrator, program_ids
        )
    
async def handle_clarification_response(session, user_message, orchestrator) -> ChatResponse:
    """Handle clarification responses flexibly"""
    
    if not session.is_awaiting_clarification():
        intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
        return await handle_data_query(session, user_message, intent, orchestrator)
    
    options = session.get_clarification_options()
    
    if not options:
        session.clear_clarification()
        return handle_unclear(session)
    
    # Use LLM to understand choice
    system_prompt = """Analyze user's response to clarification options.

Determine if they chose:
1. NUMBER (1, 2, 3)
2. ORDINAL (first, second)
3. NAME_MATCH (indicator name)
4. NEW_QUESTION

Return JSON:
{
    "type": "NUMBER" | "NAME_MATCH" | "NEW_QUESTION",
    "choice_index": 0,
    "confidence": "high",
    "reasoning": "explanation"
}"""
    
    options_text = "\n".join([f"{opt['index']}. {opt['indicator_name']}" for opt in options])
    
    prompt = f"""Options:
{options_text}

User Response: "{user_message}"

Analyze:"""
    
    try:
        response = orchestrator.llm_tools.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            response_format={"type": "json_object"},
            temperature=0.0
        )
        
        analysis = json.loads(response)
        choice_type = analysis.get("type")
        choice_index = analysis.get("choice_index")
        
        if choice_type == "NEW_QUESTION":
            session.clear_clarification()
            intent = orchestrator.extract_intent(user_message, session.get_conversation_for_llm())
            return await handle_data_query(session, user_message, intent, orchestrator)
        
        if choice_index is not None and 0 <= choice_index < len(options):
            selected = options[choice_index]
            indicator_key = selected["indicator_key"]
            
            previous_context = session.get_last_query_context() or {}
            
            query_context = {
                "indicators": [indicator_key],
                "locations": previous_context.get("locations", {}),
                "time_period": previous_context.get("time_period", {}),
                "aggregation": previous_context.get("aggregation", "sum")
            }
            
            results = orchestrator.execute_query(
                indicator_keys=[indicator_key],
                locations=query_context["locations"],
                time_period=query_context["time_period"],
                aggregation=query_context["aggregation"]
            )
            
            if not results:
                response_text = f"Found **{selected['indicator_name']}**, but no data for your criteria.\n\nTry different filters?"
            else:
                response_text = orchestrator.format_response(
                    data=results,
                    query_context=query_context,
                    user_query=user_message
                )
            
            session.add_message("assistant", response_text)
            session.set_last_query_context(query_context)
            session.clear_clarification()
            session_service.save_session(session)
            
            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False,
                metadata={"result_count": len(results)} if results else None
            )
        
        # Couldn't understand - ask again
        if session.get_clarification_count() >= 3:
            session.clear_clarification()
            return handle_unclear(session)
        
        response_text = f"""I didn't understand. You can:

1. Type a number (1-{len(options)})
2. Type the indicator name
3. Ask a new question

Options:
"""
        for opt in options:
            response_text += f"\n{opt['index']}. {opt['indicator_name']}"
        
        session.increment_clarification_count()
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=True,
            clarification_options=options,
            clarification_count=session.get_clarification_count()
        )
    
    except Exception as e:
        logger.error(f"Clarification error: {e}")
        return handle_unclear(session)


async def request_clarification(session, user_message, options, orchestrator) -> ChatResponse:
    """Request clarification from user"""
    
    response_text = "I found multiple matching indicators. Which one do you mean?\n\n"
    
    for opt in options:
        response_text += f"{opt['index']}. **{opt['indicator_name']}**\n\n\n"
    
    num_options = len(options)
    response_text += f"\n\nPlease choose by number (1-{num_options}) or name."
   
    session.set_clarification_options(options)
    session.set_original_query(user_message)
    session.add_message("assistant", response_text)
    session_service.save_session(session)
    
    return ChatResponse(
        response=response_text,
        session_id=session.session_id,
        requires_clarification=True,
        clarification_options=options,
        clarification_count=1
    )


def extract_choice_from_message(message: str) -> Optional[int]:
    """Fallback: Extract numeric choice"""
    
    if message.strip().isdigit():
        return int(message.strip())
    
    ordinals = {
        'first': 1, '1st': 1,
        'second': 2, '2nd': 2,
        'third': 3, '3rd': 3,
        'fourth': 4, '4th': 4,
        'fifth': 5, '5th': 5
    }
    
    message_lower = message.lower().strip()
    for word, num in ordinals.items():
        if word in message_lower:
            return num
    
    numbers = re.findall(r'\d+', message)
    if numbers:
        return int(numbers[0])
    
    return None

# In detect_and_rephrase function, update to handle "show for all years":

def detect_and_rephrase(session, conversation_history, new_question, orchestrator):
    """
    Enhanced to extract multiple indicators for comparison and handle context references
    """

    system_prompt = """
You are a reasoning model that analyzes conversation and extracts structured data.

**CRITICAL CONTEXT RULES:**
- "show for all years" means: use previous indicator, set year to null (all years)
- "show for 2024" means: use previous indicator, set year to 2024
- If user says "No, I want X" → they're rejecting previous result and specifying new indicator

Your task:
1. Extract location(s) - ALWAYS return as a list, even for single locations
2. Extract year and month(s) if mentioned
3. Detect if user wants monthly breakdown ("show by month", "monthly", etc.)
4. **NEW**: Detect if user is referring to previous indicator ("show for...", "for all years", "in 2024")
5. use province instead of 'state'

**Response Format (JSON)**:

{
    "indicator": "indicator name or 'previous' or null",
    "is_context_reference": true/false,  // NEW: true if "show for all years", "show for 2024", etc.
    "is_correction": true/false,  // NEW: true if "No, I want X"
    "year": [2024] or null,
    "location": ["location1", "location2"] or null,
    "location_type": "string or null",
    "month": ["jan", "feb"] or null,
    "show_by_month": true/false,
    "chart_type": "string or null",
    "rephrased_query": "string"
}

**EXAMPLES:**

Example 1 - Context reference (all years):
Previous: "Individuals tested HIV positive in 2015"
Question: "show for all years"
Output:
{
    "indicator": "previous",
    "is_context_reference": true,
    "is_correction": false,
    "year": null,  // ALL YEARS
    "location": ["Nigeria"],
    "location_type": "country",
    "month": null,
    "show_by_month": false,
    "chart_type": null,
    "rephrased_query": "Show Individuals tested HIV positive for all years"
}

Example 2 - Correction/Rejection:
Previous: "Number of individuals linked with HIV care"
Question: "No, I want Individuals tested HIV positive"
Output:
{
    "indicator": "Individuals tested HIV positive",
    "is_context_reference": false,
    "is_correction": true,  // User is correcting/rejecting
    "year": null,
    "location": ["Nigeria"],
    "location_type": "country",
    "month": null,
    "show_by_month": false,
    "chart_type": null,
    "rephrased_query": "Show Individuals tested HIV positive"
}

Example 3 - Context reference (specific year):
Previous: "Malaria cases in Lagos"
Question: "show for 2024"
Output:
{
    "indicator": "previous",
    "is_context_reference": true,
    "is_correction": false,
    "year": [2024],
    "location": ["Lagos"],
    "location_type": "province",
    "month": null,
    "show_by_month": false,
    "chart_type": null,
    "rephrased_query": "Show previous indicator for 2024"
}
"""
    
    prompt = f"""
Conversation history:
{json.dumps(conversation_history, indent=2)}

New question: "{new_question}"

Extract structured data as JSON:
"""

    response_format = {"type": "json_object"}

    result = orchestrator.llm_tools.chat_with_groq(
        prompt=prompt,
        system_prompt=system_prompt,
        response_format=response_format
    )

    try:
        parsed = json.loads(result)
        
        # Update persistent context
        context = session.get_persistent_context()
        
        # ✅ NEW: Handle context references
        if parsed.get("is_context_reference") and not parsed.get("is_correction"):
            # User said "show for all years" or "show for 2024"
            if parsed.get("indicator") == "previous" or not parsed.get("indicator"):
                if context.indicator_names:
                    parsed["indicator"] = "previous"
                    parsed["use_context_indicator"] = True
                    logger.info(f"♻️ Context reference detected - using previous indicator: {context.indicator_names}")
                else:
                    logger.warning("⚠️ User referenced context but no previous indicator found")
        
        # ✅ NEW: Handle corrections/rejections
        if parsed.get("is_correction"):
            # User is rejecting previous result
            logger.info(f"🔄 User correction detected - new indicator: {parsed.get('indicator')}")
            # Clear previous clarification state
            session.clear_clarification()
        
        # Update indicator if new one detected (not "previous")
        if parsed.get("indicator") and parsed.get("indicator") != "previous":
            logger.info(f"🆕 New indicator detected: {parsed.get('indicator')}")
        
        # Update year
        if parsed.get("year") is not None:
            try:
                if isinstance(parsed.get("year"), list) and len(parsed.get("year")) > 0:
                    year_int = int(parsed.get("year")[0])
                else:
                    year_int = int(parsed.get("year"))
                session.update_persistent_context(year=year_int)
            except (ValueError, TypeError):
                # If year is null or "all", set to None
                session.update_persistent_context(year=None)
                logger.info("📅 Year set to null (all years)")
        
        if parsed.get("location") is not None and parsed.get("location_type") is not None:
            location_value = parsed.get("location")
            
            if isinstance(location_value, str):
                location_value = [loc.strip() for loc in location_value.split(",")]
            elif not isinstance(location_value, list):
                location_value = [location_value]
            
            location_dict = {parsed.get("location_type"): location_value}
            session.update_persistent_context(location=location_dict)
            logger.info(f"📍 Locations: {location_value}")
        
        if parsed.get("month") is not None:
            session.update_persistent_context(month=parsed.get("month"))
        
        if parsed.get("chart_type") is not None:
            session.update_persistent_context(chart_type=parsed.get("chart_type"))
        
        return parsed
    
    except json.JSONDecodeError:
        return {
            "error": "Invalid response format from LLM",
            "raw_response": result
        }


async def handle_comparison_query(
    session,
    user_message: str,
    intent: dict,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None
) -> ChatResponse:
    """
    Handle requests to compare multiple indicators
    """
    logger.info(f"🔀 Handling comparison query")
    
    indicator_terms = intent.get("indicators", [])
    
    if len(indicator_terms) < 2:
        response_text = "I need at least two indicators to compare. Could you specify what you'd like to compare?"
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    
    logger.info(f"📊 Comparing indicators: {indicator_terms}")
    
    # Resolve each indicator separately
    all_indicator_keys = []
    failed_indicators = []
    
    for term in indicator_terms:
        result = orchestrator.resolve_indicators(
            search_terms=[term],
            user_query=term,
            conversation_history=session.get_conversation_for_llm(),
            year=None,
            locations=None,
            program_ids=program_ids
        )
        
        keys = result.get("selected_keys")
        clarification = result.get("clarification_needed")
        
        if keys:
            all_indicator_keys.extend(keys)
            logger.info(f"✅ Resolved '{term}' to key: {keys[0]}")
        elif clarification:
            # Store for later clarification
            failed_indicators.append({"term": term, "options": clarification})
        else:
            failed_indicators.append({"term": term, "options": None})
    
    # If any indicator failed, ask for clarification
    if failed_indicators:
        if failed_indicators[0].get("options"):
            response_text = f"I found multiple matches for **{failed_indicators[0]['term']}**. Which one do you mean?\n\n"
            for i, opt in enumerate(failed_indicators[0]['options'][:5]):
                response_text += f"{i+1}. {opt['indicator_name']}\n\n\n"
            response_text += "\nPlease choose by number or name."
            
            session.set_clarification_options(failed_indicators[0]['options'])
            session.metadata['comparison_pending'] = {
                "resolved_keys": all_indicator_keys,
                "pending_term": failed_indicators[0]['term'],
                "remaining_terms": [f['term'] for f in failed_indicators[1:]]
            }
            
            session.add_message("assistant", response_text)
            session_service.save_session(session)
            
            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=True,
                clarification_options=failed_indicators[0]['options']
            )
        else:
            response_text = f"I couldn't find an indicator matching **{failed_indicators[0]['term']}**. Could you rephrase?"
            session.add_message("assistant", response_text)
            session_service.save_session(session)
            return ChatResponse(
                response=response_text,
                session_id=session.session_id,
                requires_clarification=False
            )
    
    # All indicators resolved - execute comparison
    if len(all_indicator_keys) < 2:
        response_text = "I need at least two indicators to compare. Please specify both indicators."
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    
    logger.info(f"✅ Comparing {len(all_indicator_keys)} indicators: {all_indicator_keys}")
    
    # Get context for time/location
    context = session.get_persistent_context()
    time_period = {"year": context.year} if context.year else {}
    locations = context.location or {}
    
    # Execute query for all indicators
    results = orchestrator.execute_query(
        indicator_keys=all_indicator_keys,
        locations=locations,
        time_period=time_period,
        aggregation="sum"
    )
    
    if not results:
        response_text = "I found the indicators but no data for your criteria. Try different filters?"
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    
    # Format comparison response
    query_context = {
        "indicators": all_indicator_keys,
        "locations": locations,
        "time_period": time_period,
        "aggregation": "sum",
        "is_comparison": True
    }
    
    response_text = orchestrator.format_response(
        data=results,
        query_context=query_context,
        user_query=user_message
    )
    
    chart_data = None
    chart_type = None
    # Try to get chart type from intent or context
    if 'chart_type' in intent and intent['chart_type']:
        chart_type = intent['chart_type']
    elif hasattr(context, 'chart_type') and context.chart_type:
        chart_type = context.chart_type
    try:
        chart_service = get_chart_service(orchestrator.llm_tools)
        chart_data = await chart_service.generate_chart_async(
            data=results,
            user_query=user_message,
            query_context={**query_context, "chart_type": chart_type} if chart_type else query_context
        )
        if chart_data:
            logger.info(f"📊 Chart generated: {chart_data.get('type')}")
    except Exception as e:
        logger.error(f"Chart generation failed (non-blocking): {e}")
    session.add_message("assistant", response_text)
    session.set_last_query_context(query_context)
    session_service.save_session(session)
    return ChatResponse(
        response=response_text,
        session_id=session.session_id,
        requires_clarification=False,
        chart=chart_data,
        metadata={
            "result_count": len(results),
            "comparison": True,
            "has_chart": chart_data is not None
        }
    )


async def handle_browse_indicators(
    session,
    user_message: str,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None
) -> ChatResponse:
    """
    Show user available indicators when they ask "what indicators do you have"
    """
    logger.info(f"📚 User browsing available indicators")
    
    from services.neo4j_service import Neo4jService
    neo4j = Neo4jService()
    
    # Get top indicators by data count
    query = """
    MATCH (m:Measurement)-[:MEASURES]->(i:Indicator)
    WHERE m.indicator_value IS NOT NULL
    """
    
    params = {}
    if program_ids:
        query += " AND i.program_id IN $program_ids"
        params["program_ids"] = program_ids
    
    query += """
    WITH i, count(m) as data_count
    ORDER BY data_count DESC
    LIMIT 20
    RETURN i.indicator_key as indicator_key,
           i.indicator_name as indicator_name,
           i.program_id as program_id,
           data_count
    """
    
    try:
        popular = neo4j.execute_query(query, params)
        
        if not popular:
            response_text = "I don't have indicator data available right now. Please try again later."
        else:
            response_text = f"Here are **{len(popular)} popular indicators** I can help you with:\n\n"
            
            for i, ind in enumerate(popular, 1):
                response_text += f"{i}. **{ind['indicator_name']}** ({ind['data_count']:,} data points)\n\n\n"
            
            response_text += "\n💡 You can ask me about any of these! For example:\n"
            response_text += f"- 'Show me {popular[0]['indicator_name']} in Lagos'\n"
            response_text += f"- 'Compare {popular[0]['indicator_name']} with {popular[1]['indicator_name']}'\n"
            response_text += f"- 'Trend of {popular[0]['indicator_name']} over years'"
        
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )
    
    except Exception as e:
        logger.error(f"Browse indicators failed: {e}")
        response_text = "I can help you with various health indicators like malaria cases, HIV testing, vaccination coverage, and more. What would you like to know?"
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )


async def handle_negative_feedback(
    session,
    user_message: str,
    orchestrator: MCPOrchestrator,
    program_ids: Optional[List[int]] = None
) -> ChatResponse:
    """
    Handle negative feedback - show alternative indicators
    """
    logger.info(f"😔 User expressed dissatisfaction")
    
    # Check if there were previous clarification options
    last_options = session.get_clarification_options()
    
    if last_options and len(last_options) > 5:
        # Show next 5 options
        next_options = last_options[5:10]
        
        response_text = "I apologize! Here are **5 more options** that might be what you're looking for:\n\n"
        
        for i, opt in enumerate(next_options, 6):
            response_text += f"{i}. **{opt['indicator_name']}**\n\n\n"
        
        response_text += "\nPlease choose by number (6-10) or name, or tell me more about what you need!"
        
        session.set_clarification_options(last_options)  # Keep full list
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=True,
            clarification_options=next_options
        )
    else:
        # Generic apology and fresh start
        response_text = """
        <p>I apologize that wasn't helpful! Let's try again.</p>
        <p>Could you describe what health data you're looking for? For example:</p>
        <ul>
        <li>'Malaria confirmed cases in Lagos'</li>
        <li>'HIV testing coverage trends'</li>
        <li>'Vaccination rates by state'</li>
        </ul>
        <p>What would you like to know?</p>
        """
        
        session.clear_clarification()
        session.add_message("assistant", response_text)
        session_service.save_session(session)
        
        return ChatResponse(
            response=response_text,
            session_id=session.session_id,
            requires_clarification=False
        )