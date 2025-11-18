#llm_tool.py
from groq import Groq
from typing import Dict, Any, List
import json
import logging
from typing import Optional, List

logger = logging.getLogger(__name__)

model_name = 'llama-3.3-70b-versatile'

class LLMTools:
    """LLM tools for MCP server"""
    
    def __init__(self, groq_api_key: str, model: str = "llama-3.3-70b-versatile"):
        if not groq_api_key:
            raise ValueError("Groq API Key is required!")
        
        self.client = Groq(api_key=groq_api_key)
        self.model = model
        self.model_name = model

    def chat_with_groq(
        self,
        prompt: str,
        system_prompt: str = None,
        temperature: float = 0.7,
        max_tokens: int = 2000,
        response_format: dict = None
    ) -> str:
        """Chat with Groq API"""
        
        messages = []
        
        if system_prompt:
            messages.append({
                "role": "system",
                "content": system_prompt
            })
        
        messages.append({
            "role": "user",
            "content": prompt
        })
        
        try:
            payload = {
                "model": self.model_name,
                "messages": messages,
                "temperature": temperature,
                "max_tokens": max_tokens
            }
            
            if response_format:
                payload["response_format"] = response_format
            
            response = self.client.chat.completions.create(**payload)
            
            return response.choices[0].message.content
        
        except Exception as e:
            logger.error(f"Groq API error: {e}")
            raise

    def check_missing_context(
        self,
        user_query: str,
        conversation_history: List[Dict[str, str]],
        extracted_intent: Dict[str, Any],
        current_context: Optional[Dict[str, Any]] = None  # ADD THIS PARAMETER
    ) -> Dict[str, Any]:
        """
        Check if essential context is missing and determine what to ask
        Now checks existing context before asking for clarification
        """
        
        # Check what's already in context
        has_indicator = False
        has_year = False
        has_location = False
        
        if current_context:
            has_indicator = (current_context.get('indicator_keys') and 
                            len(current_context.get('indicator_keys', [])) > 0)
            has_year = current_context.get('year') is not None
            has_location = current_context.get('location') is not None
            
            logger.info(f"📋 Current context: indicator={has_indicator}, year={has_year}, location={has_location}")
        
        system_prompt  = """
You are a healthcare data assistant analyzing if a query has sufficient information.

**CONTEXT AWARENESS:**
- Check if information already exists in context before asking.
- Only ask for what's truly missing.

**CRITICAL RULES:**
1. ALWAYS ask for ALL THREE (disease/indicator, year, location) in ONE question if any are missing.
2. Skip fields that are already in context.
3. Show the user what values are being used from context.

**WHEN TO ASK:**
- Disease/Indicator: Required unless in context or user says "all"/"any".
- Year: Required unless in context or temporal aggregation ("trend", "over time").
- Location: Required unless in context or explicitly nationwide.

**OUTPUT FORMAT (MUST RETURN JSON):**
{
    "needs_clarification": true/false,
    "missing_fields": ["indicator", "year", "location"],
    "unified_question": true,
    "clarification_question": "string",
    "using_from_context": {
        "indicator": "malaria cases",
        "year": 2024,
        "location": "Lagos"
    },
    "confidence": "high",
    "reasoning": "explanation"
}

---

### **EXAMPLES**

#### Example 1:
**User Query:** "Show me total cases."
**Context:** None

**Expected Output:**
{
    "needs_clarification": true,
    "missing_fields": ["indicator", "year", "location"],
    "unified_question": true,
    "clarification_question": "Which disease or indicator, year, and location should I use?",
    "using_from_context": {},
    "confidence": "high",
    "reasoning": "The user asked for total cases without specifying disease, year, or location, all of which are required."
}

---

#### Example 2:
**User Query:** "Show me malaria cases."
**Context:** None

**Expected Output:**
{
    "needs_clarification": true,
    "missing_fields": ["year", "location"],
    "unified_question": true,
    "clarification_question": "For malaria cases, which year and location should I use?",
    "using_from_context": {
        "indicator": "malaria cases"
    },
    "confidence": "high",
    "reasoning": "Indicator is provided but year and location are missing."
}

---

#### Example 3:
**User Query:** "Show me 2024 malaria cases in Lagos."
**Context:** None

**Expected Output:**
{
    "needs_clarification": false,
    "missing_fields": [],
    "unified_question": false,
    "clarification_question": "",
    "using_from_context": {
        "indicator": "malaria cases",
        "year": 2024,
        "location": "Lagos"
    },
    "confidence": "high",
    "reasoning": "All required fields are provided."
}

---

#### Example 4:
**User Query:** "What are the HIV trends in Nigeria?"
**Context:** None

**Expected Output:**
{
    "needs_clarification": false,
    "missing_fields": [],
    "unified_question": false,
    "clarification_question": "",
    "using_from_context": {
        "indicator": "HIV",
        "location": "Nigeria"
    },
    "confidence": "high",
    "reasoning": "User asked for 'trends', so year is implicitly temporal/aggregated."
}

---

#### Example 5:
**User Query:** "Show me total cases in 2022."
**Context:** {"location": "Kenya"}

**Expected Output:**
{
    "needs_clarification": true,
    "missing_fields": ["indicator"],
    "unified_question": true,
    "clarification_question": "For 2022 in Kenya, which disease or indicator should I use?",
    "using_from_context": {
        "year": 2022,
        "location": "Kenya"
    },
    "confidence": "high",
    "reasoning": "Year and location are known, but disease/indicator is missing."
}

---

#### Example 6:
**User Query:** "Show malaria cases in Lagos."
**Context:** {"year": 2023}

**Expected Output:**
{
    "needs_clarification": false,
    "missing_fields": [],
    "unified_question": false,
    "clarification_question": "",
    "using_from_context": {
        "indicator": "malaria cases",
        "location": "Lagos",
        "year": 2023
    },
    "confidence": "high",
    "reasoning": "All fields are present when combined with context."
}
"""

        
        # Build context including what's already available
        context_info = ""
        if current_context:
            if has_indicator:
                context_info += f"\nAlready have indicator: {current_context.get('indicator_names', ['in context'])}"
            if has_year:
                context_info += f"\nAlready have year: {current_context.get('year', 'in context')}"
            if has_location:
                context_info += f"\nAlready have location: {current_context.get('location', 'in context')}"
        
        context = "\n".join([
            f"{msg['role']}: {msg['content']}" 
            for msg in conversation_history[-6:]
        ])
        
        intent_summary = f"""
    Extracted Intent:
    - Intent Type: {extracted_intent.get('intent')}
    - Indicators: {extracted_intent.get('indicators', [])}
    - Locations: {extracted_intent.get('locations', {})}
    - Time Period: {extracted_intent.get('time_period', {})}
    - Aggregation: {extracted_intent.get('aggregation')}

    Current Context:{context_info if context_info else " None"}
    """
        
        prompt = f"""Previous Conversation:
    {context}

    {intent_summary}

    Current Query: "{user_query}"

    Check what's missing. If ANY of the three (indicator, year, location) are missing, ask for ALL missing ones in ONE question:
    """
        
        try:
            response = self.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=500
            )
            
            result = json.loads(response)
            
            if result.get("needs_clarification"):
                logger.info(f"🤔 Missing context: {result.get('missing_fields')}")
                logger.info(f"📝 Will ask: {result.get('clarification_question')}")
            
            return result
        
        except Exception as e:
            logger.error(f"Context check failed: {e}")
            return {
                "needs_clarification": False,
                "confidence": "low"
            }



    def build_complete_query_from_responses(
        self,
        original_query: str,
        collected_responses: Dict[str, str],
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """
        Build a complete query from original query + collected responses
        
        Args:
            original_query: "show me cases"
            collected_responses: {"disease": "malaria", "year": "2024", "location": "Lagos"}
            
        Returns:
            Complete intent with all parameters filled
        """
        
        system_prompt = """You are building a complete healthcare data query from fragments.

Combine the original query with collected information into a structured query.

**RETURN JSON:**
{
    "complete_query": "malaria cases in Lagos in 2024",
    "indicators": ["malaria", "cases", "confirmed", "positive"],
    "locations": {"province": "Lagos"},
    "time_period": {"year": 2024},
    "aggregation": "sum",
    "confidence": "high"
}

**RULES:**
- Merge all information logically
- Fix spelling and expand terms
- Include synonyms for indicators
- Infer aggregation type from query"""
        
        context = "\n".join([
            f"{msg['role']}: {msg['content']}" 
            for msg in conversation_history[-10:]
        ])
        
        responses_text = "\n".join([f"- {k}: {v}" for k, v in collected_responses.items()])
        
        prompt = f"""Original Query: "{original_query}"

Collected Information:
{responses_text}

Conversation Context:
{context}

Build complete structured query:"""
        
        try:
            response = self.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=800
            )
            
            result = json.loads(response)
            
            logger.info(f"🔨 Built complete query: {result.get('complete_query')}")
            
            return result
        
        except Exception as e:
            logger.error(f"Query building failed: {e}")
            return {
                "complete_query": original_query,
                "indicators": [],
                "confidence": "low"
            }
    def check_if_user_wants_to_escape(
        self,
        user_response: str,
        current_question: str,
        expected_field: str
    ) -> Dict[str, Any]:
        """
        Detect if user wants to cancel/change topic instead of answering the clarification question
        
        Returns:
        {
            "wants_to_escape": true/false,
            "action": "CANCEL" | "NEW_QUESTION" | "CONTINUE",
            "reason": "explanation",
            "confidence": "high/medium/low"
        }
        """
        
        system_prompt = """Detect if the user wants to ESCAPE the current question flow.

    **ESCAPE SIGNALS (wants_to_escape=true):**
    - "never mind", "nvm", "forget it", "cancel", "skip"
    - "actually, I want...", "no wait...", "instead..."
    - Asking a COMPLETELY DIFFERENT question (not answering current one)
    - "I don't know", "not sure", "doesn't matter"
    - Generic conversation: "hello", "thanks", "ok cool"

    **CONTINUE SIGNALS (wants_to_escape=false):**
    - Actually answering the question (year, location, disease name)
    - Partial answers: "2024", "Lagos", "just show me all"
    - Clarifications about the SAME topic: "what locations do you have?"

    **ACTIONS:**
    - CANCEL: "nvm", "forget it", "cancel", "skip"
    - NEW_QUESTION: User asked something completely different
    - CONTINUE: User is answering the question

    **EXAMPLES:**

    Current Question: "Which year?"
    Response: "2024" → {"wants_to_escape": false, "action": "CONTINUE"}
    Response: "nvm" → {"wants_to_escape": true, "action": "CANCEL"}
    Response: "what about HIV cases?" → {"wants_to_escape": true, "action": "NEW_QUESTION"}
    Response: "doesn't matter" → {"wants_to_escape": true, "action": "CANCEL"}

    Current Question: "Which location?"
    Response: "Lagos" → {"wants_to_escape": false, "action": "CONTINUE"}
    Response: "actually, show me vaccination data" → {"wants_to_escape": true, "action": "NEW_QUESTION"}
    Response: "forget it" → {"wants_to_escape": true, "action": "CANCEL"}

    **RETURN JSON:**
    {
        "wants_to_escape": true,
        "action": "NEW_QUESTION",
        "reason": "User asked about different indicator",
        "new_query": "extracted new question if NEW_QUESTION",
        "confidence": "high"
    }

    Be sensitive to user's intent - if they're clearly changing subject, let them escape!"""
        
        prompt = f"""Current Question: "{current_question}"
    Expected Field: {expected_field}

    User's Response: "{user_response}"

    Does the user want to escape this question flow?"""
        
        try:
            response = self.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=300
            )
            
            result = json.loads(response)
            
            if result.get("wants_to_escape"):
                logger.info(f"🚪 Escape detected: {result.get('reason')}")
            
            return result
        
        except Exception as e:
            logger.error(f"Escape detection failed: {e}")
            # Default to continuing if detection fails
            return {
                "wants_to_escape": False,
                "action": "CONTINUE",
                "confidence": "low"
            }




    def extract_answer_from_response(
        self,
        user_response: str,
        question_context: str,
        expected_field: str
    ) -> Dict[str, Any]:
        """
        Extract the answer to a clarification question
        NOW HANDLES: 
        - Combined "year_and_location" responses
        - Partial responses (year only, location only)
        - Default values (Nigeria, all years)
        """
        
        # Check if this is a combined question
        is_combined = expected_field == "year_and_location"
        
        if is_combined:
            system_prompt = """Extract BOTH year and location from a combined response.

    **CRITICAL: HANDLE PARTIAL RESPONSES GRACEFULLY**
    - If user provides ONLY year → Accept it, set location to "Nigeria" (country-level)
    - If user provides ONLY location → Accept it, set year to "all_years"
    - If user provides BOTH → Use both values
    - If user says "all" → Set both to "all"

    **DEFAULT VALUES:**
    - Missing year → "all_years"
    - Missing location → "Nigeria" (country-level, all provinces)

    **RETURN JSON:**
    {
        "field": "year_and_location",
        "year": "2024" | "all_years",
        "location": "Lagos" | "Nigeria" | "all",
        "partial_response": true/false,
        "raw_value": "user's exact words",
        "confidence": "high/medium/low",
        "needs_more_info": false,
        "reasoning": "explanation"
    }

    **EXAMPLES:**

    Response: "2024 in Lagos" 
    → {"year": "2024", "location": "Lagos", "partial_response": false, "confidence": "high"}

    Response: "just 2024" / "2024" / "2024 year"
    → {"year": "2024", "location": "Nigeria", "partial_response": true, "confidence": "high", "reasoning": "User provided year only, defaulting location to Nigeria"}

    Response: "Lagos" / "Lagos only"
    → {"year": "all_years", "location": "Lagos", "partial_response": true, "confidence": "high", "reasoning": "User provided location only, defaulting year to all years"}

    Response: "all" / "everything"
    → {"year": "all_years", "location": "Nigeria", "partial_response": false, "confidence": "high"}

    Response: "2023 Kano"
    → {"year": "2023", "location": "Kano", "partial_response": false, "confidence": "high"}

    Response: "all years in Lagos"
    → {"year": "all_years", "location": "Lagos", "partial_response": false, "confidence": "high"}

    Response: "2024 all locations" / "2024 everywhere"
    → {"year": "2024", "location": "Nigeria", "partial_response": false, "confidence": "high"}

    **KEY RULE:** NEVER set needs_more_info=true for partial responses. Always accept what the user provides and use defaults for missing parts!"""
            
            prompt = f"""Question Asked: "{question_context}"

    User's Response: "{user_response}"

    Extract year and location, using defaults (Nigeria, all_years) for missing parts:"""
        
        else:
            system_prompt = f"""Extract the answer to a clarification question.

    Current Question: About {expected_field}

    **DEFAULT VALUES:**
    - If {expected_field} is "year" and unclear → "all_years"
    - If {expected_field} is "location" and unclear → "Nigeria"

    **RETURN JSON:**
    {{
        "field": "{expected_field}",
        "value": "extracted value",
        "raw_value": "user's exact words",
        "confidence": "high/medium/low",
        "needs_more_info": false,
        "reasoning": "explanation"
    }}

    **EXAMPLES:**

    Question: "Which year?"
    Response: "2024" → {{"value": "2024", "confidence": "high"}}
    Response: "all" → {{"value": "all_years", "confidence": "high"}}
    Response: "doesn't matter" → {{"value": "all_years", "confidence": "medium"}}

    Question: "What disease?"
    Response: "malaria" → {{"value": "malaria", "confidence": "high"}}

    Question: "Which location?"
    Response: "Lagos" → {{"value": "Lagos", "confidence": "high"}}
    Response: "all" → {{"value": "Nigeria", "confidence": "high"}}
    Response: "everywhere" → {{"value": "Nigeria", "confidence": "high"}}
    Response: "doesn't matter" → {{"value": "Nigeria", "confidence": "medium"}}

    Be flexible and use defaults when user is vague!"""
            
            prompt = f"""Question Asked: "{question_context}"

    User's Response: "{user_response}"

    Extract the {expected_field}, using defaults if unclear:"""
        
        try:
            response = self.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.1,
                max_tokens=300
            )
            
            result = json.loads(response)
            
            if is_combined:
                year = result.get('year', 'all_years')
                location = result.get('location', 'Nigeria')
                
                logger.info(f"✅ Extracted year: {year}, location: {location}")
                
                if result.get('partial_response'):
                    logger.info(f"📝 Partial response - using defaults: {result.get('reasoning')}")
                
                # Ensure we never say needs_more_info for partial responses
                result['needs_more_info'] = False
                result['confidence'] = 'high' if not result.get('partial_response') else 'medium'
            else:
                logger.info(f"✅ Extracted {expected_field}: {result.get('value')}")
            
            return result
        
        except Exception as e:
            logger.error(f"Answer extraction failed: {e}")
            
            # Default fallback values
            if is_combined:
                return {
                    "field": "year_and_location",
                    "year": "all_years",
                    "location": "Nigeria",
                    "partial_response": True,
                    "confidence": "low",
                    "reasoning": "Extraction failed, using defaults"
                }
            else:
                default_value = "all_years" if expected_field == "year" else ("Nigeria" if expected_field == "location" else user_response)
                return {    
                    "field": expected_field,
                    "value": default_value,
                    "confidence": "low"
                }

    def extract_intent(
        self,
        user_message: str,
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Extract structured intent from user message with intelligent spelling correction and understanding"""
        system_prompt ="""You are an expert at understanding healthcare data queries and natural conversations. 
Your job is to extract the user's intent accurately, even from short or misspelled phrases.

---

### ⚠️ CRITICAL DETECTION RULES

**NEGATIVE_FEEDBACK / CORRECTIONS:**
- "No" + new indicator name → NEGATIVE_FEEDBACK with new indicator
- "Not this, I want X" → NEGATIVE_FEEDBACK with correction
- "No, show me X" → NEGATIVE_FEEDBACK with new request
- "This is wrong" → NEGATIVE_FEEDBACK

**Examples:**
- "No, I want Individuals tested HIV positive" → NEGATIVE_FEEDBACK, extract "Individuals tested HIV positive"
- "No, not this" → NEGATIVE_FEEDBACK, no new indicator
- "Show me something else" → NEGATIVE_FEEDBACK

**CONTEXT REFERENCES:**
- "show for all years" → DATA_QUERY with year=null
- "show for 2024" → DATA_QUERY with year=2024
- "in Lagos" → DATA_QUERY with location=Lagos

---

### 🔍 INTENT TYPES
Choose exactly one:
- **NEGATIVE_FEEDBACK** → User rejects previous result: "No", "wrong", "not this", "No I want X"
- **DATA_QUERY** → The user is asking for or implying health data, metrics, or statistics.
- **COMPARISON_QUERY** → The user wants to compare TWO OR MORE indicators
- **BROWSE_INDICATORS** → User asks "what indicators do you have"
- **GENERAL_QUESTION** → Asking for explanations or general info, not data retrieval.
- **GREETING** → "Hi", "Hello", etc.
- **UNCLEAR** → Nonsense or impossible to interpret.

---

### 🧾 RETURN JSON
{
    "intent": "NEGATIVE_FEEDBACK",
    "original_query": "No, I want Individuals tested HIV positive",
    "corrected_query": "Individuals tested HIV positive",
    "indicators": ["Individuals tested HIV positive"],  // NEW indicator if correction
    "is_correction": true,  // NEW: true if user is correcting/rejecting
    "new_request": "Individuals tested HIV positive",  // What user wants instead
    "sentiment": "negative",
    "confidence": "high"
}
---

### 🧠 EXAMPLES

#### ✅ DATA_QUERY (default)
- "Total malaria cases"
- "Malaria deaths in 2024"
- "Show HIV testing trend by year"
- "ANC coverage in Lagos"
- "TB patients by facility"
- "Snake bite cases"
- "HIV positive people"

All these must be treated as **DATA_QUERY**, regardless of context.

---

#### ✅ COMPARISON_QUERY (NEW)
- "Compare malaria cases with malaria deaths"
- "Malaria confirmed vs presumed cases"
- "Show HIV tests and HIV positive results"
- "Deaths from TB compared to TB cases"
- "Immunization coverage vs dropout rate"
- "HIV testing trend vs malaria cases in 2023"

These indicate **comparison intent** and should have **comparison_requested: true** 
and **2 or more indicators** in the output.

---

#### ✅ BROWSE_INDICATORS (NEW)
- "What indicators do you have?"
- "Show me available indicators"
- "List all indicators"
- "What kind of data can you show?"

Intent → **BROWSE_INDICATORS**

---

#### ✅ NEGATIVE_FEEDBACK (NEW)
- "No, this is wrong"
- "Not what I wanted"
- "Show me something else"
- "This is not helpful"

Intent → **NEGATIVE_FEEDBACK**

---

#### ✅ GENERAL_QUESTION
- "What is malaria?"
- "How is HIV transmitted?"
- "What does ANC mean?"

Intent → **GENERAL_QUESTION**

---

#### ✅ GREETING
- "Hi"
- "Hello"
- "Good morning"

Intent → **GREETING**

---

#### ✅ UNCLEAR
- "asdfgh"
- "??"
- "show show show"
Intent → **UNCLEAR**

---

### 🩺 SPELLING CORRECTION (MANDATORY)
Fix all typos before interpretation:
- "Malaaria" → "malaria"
- "vacination" → "vaccination"
- "Lagso" → "Lagos"
- "peopl" → "people"
- "diagnosd" → "diagnosed"
- "positiv" → "positive"
- "covrage" → "coverage"
- "imunization" → "immunization"

Always return corrected terms in both the `corrected_query` and `spelling_corrections`.

---

### 📊 INDICATORS
- For **DATA_QUERY**, extract a single indicator if only one is mentioned.
- For **COMPARISON_QUERY**, extract **two or more indicators** as a list.
  Example:
  - Input: "Compare malaria cases with malaria deaths"
  - Output: indicators: ["Malaria cases", "Malaria deaths"]
- Indicators must be **meaningful, specific phrases** (e.g., "HIV positive people", "ANC coverage").
- Do **not** return partial or generic words like "cases", "confirmed", or "people" alone.

---

### 📍 LOCATIONS
Extract geographic names (state, LGA, ward, facility) and correct spellings.
Ignore "Nigeria" (it’s the default country).
Example:
- "TB cases in Lagso" → {"province": "Lagos"}

---

### 🕒 TIME PERIOD
Recognize patterns like:
- "in 2024" → {"year": 2024}
- "2023 to 2025" → {"start_year": 2023, "end_year": 2025}
- "March 2024" → {"year": 2024, "month": 3}
- "Q1 2024" → {"year": 2024, "quarter": 1}

---

### 📈 AGGREGATION
- "show by year" / "trend" → "time_series"
- "compare" / "vs" → "comparison"
- "total" / "sum" → "sum"
- "average" / "mean" → "average"
Default → "sum"

---

### 😀 SENTIMENT (NEW)
Detect user's sentiment:
- Positive → “great”, “thanks”, “good job”
- Negative → “wrong”, “not helpful”, “bad”
- Neutral → Default for factual requests

---

### 🧾 RETURN JSON
{
    "intent": "DATA_QUERY" | "COMPARISON_QUERY" | "BROWSE_INDICATORS" | "NEGATIVE_FEEDBACK" | "GENERAL_QUESTION" | "GREETING" | "UNCLEAR",
    "original_query": "user input here",
    "corrected_query": "corrected user input here",
    "indicators": ["Malaria confirmed cases", "Malaria deaths"],
    "comparison_requested": true,
    "locations": {"province": "Lagos"},
    "time_period": {"year": 2024},
    "aggregation": "sum",
    "sentiment": "neutral",
    "clarification_choice": null,
    "reference_previous": false,
    "topic_change": false,
    "spelling_corrections": {
        "Malaaria": "malaria",
        "Lagso": "Lagos"
    },
    "confidence": "high"
}
"""

        # Build conversation context
        context = "\n".join([
            f"{msg['role']}: {msg['content']}" 
            for msg in conversation_history[-6:]
        ])
        
        prompt = f"""Previous Conversation:
{context}

Current User Message: "{user_message}"

Extract structured intent, CORRECT ALL SPELLING ERRORS, and return as JSON:"""
        
        try:
            response = self.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.0,
                max_tokens=1000
            )
            
            intent = json.loads(response)
            
            # Log intent and corrections
            logger.info(f"🎯 Extracted intent: {intent.get('intent')}")
            
            if intent.get('spelling_corrections'):
                logger.info(f"🔧 Spelling corrections: {intent.get('spelling_corrections')}")
            
            if intent.get('corrected_query') and intent.get('corrected_query') != user_message:
                logger.info(f"📝 Corrected: '{user_message}' → '{intent.get('corrected_query')}'")
            
            if intent.get('indicators'):
                logger.info(f"🔍 Extracted indicator terms: {intent.get('indicators')}")
            
            return intent
        
        except json.JSONDecodeError as e:
            logger.error(f"Failed to parse intent JSON: {e}")
            return {"intent": "UNCLEAR"}
        
        except Exception as e:
            logger.error(f"Intent extraction error: {e}", exc_info=True)
            return {"intent": "UNCLEAR"}

    def select_best_indicator(
        self,
        user_query: str,
        candidates: List[Dict[str, Any]],
        conversation_history: List[Dict[str, str]]
    ) -> Dict[str, Any]:
        """Select the most appropriate indicator from candidates using LLM with strict relevance filtering"""
        
        cleaned_candidates = [
            {
                "indicator_key": c["indicator_key"],
                "indicator_name": c["indicator_name"],
                "score": c.get("score", 0)
            }
            for c in candidates
        ]
        
        logger.info(f"🤖 LLM selecting from {len(candidates)} candidates for query: '{user_query}'")
        
        # --- system prompt now uses f-string instead of .format() ---
        system_prompt = f"""You are an EXPERT at matching healthcare queries to the CORRECT indicator.

    **CRITICAL INSTRUCTION: READ THE USER QUERY CAREFULLY**

    The user's query is: "{user_query}"

    Your task is to find indicators that DIRECTLY answer this query. Be EXTREMELY strict about relevance.

    2. **UNCERTAIN BETWEEN TOP CANDIDATES (2-5 indicators with similar high scores):**
   - Multiple indicators are VERY SIMILAR and score ≥ 0.85
   - You cannot confidently pick just one
   - Action: **CLARIFY** (let user choose)
   - Example: 
     - [2760] "Individuals tested HIV positive" (score=9.84)
     - [2646] "HTS People who tested HIV positive and received results" (score=9.83)
   - These are too similar → Ask user to clarify

3. **FUNDAMENTALLY DIFFERENT OPTIONS:**
   - Multiple indicators with different meanings (confirmed vs suspected, new vs cumulative)
   - Action: **CLARIFY**
   - Example:
     - [100] "Malaria confirmed cases"
     - [101] "Malaria suspected cases"
     
    ---

    **STRICT MATCHING RULES:**

    1. **EXACT INTENT MATCHING - EXAMPLES:**

    Query: "total HIV cases" or "HIV cases"
    ✅ ACCEPT: "Number of people tested HIV positive"
    ✅ ACCEPT: "People living with HIV"
    ✅ ACCEPT: "HIV positive individuals"
    ❌ REJECT: "Co-infected persons on CPT"
    ❌ REJECT: "Infants born to HIV infected women"
    ❌ REJECT: "Partners of people living with HIV"
    ❌ REJECT: "HIV testing kits distributed"

    Query: "malaria cases"
    ✅ ACCEPT: "Malaria confirmed cases"
    ✅ ACCEPT: "People diagnosed with malaria"
    ❌ REJECT: "Malaria bed nets distributed"
    ❌ REJECT: "Malaria training sessions"

    Query: "TB deaths"
    ✅ ACCEPT: "TB mortality"
    ✅ ACCEPT: "Deaths from tuberculosis"
    ❌ REJECT: "TB cases"
    ❌ REJECT: "TB patients on treatment"

    2. **POPULATION SCOPE:**
    - "total cases" / "HIV cases" → Should measure GENERAL POPULATION, not subsets
    - ❌ REJECT indicators about specific subgroups (infants, pregnant women, co-infected)
    - ✅ ACCEPT broader indicators that measure the full population

    3. **KEYWORD VALIDATION:**
    - For "cases": indicator must contain "cases", "positive", "confirmed", "diagnosed", "infected"
    - For "deaths": indicator must contain "death", "mortality", "died", "deceased"
    - For "total": avoid indicators with "subset", "subgroup", "pregnant", "infant", "co-infected"

    4. **SEMANTIC DISTANCE - BE STRICT:**
    - Score 0.9–1.0: Perfect match (SELECT)
    - Score 0.7–0.9: Good match (consider for CLARIFY)
    - Score 0.5–0.7: Weak match (only if nothing better)
    - Score <0.5: Not relevant (REJECT)

    ---

    **DECISION PROCESS:**
    1. Read user query carefully
    2. For each candidate, ask: "Does this DIRECTLY answer the user's question?"
    3. Assign relevance score (0.0–1.0)
    4. Filter out scores <0.7
    5. 
    - If 1 indicator with score ≥ 0.9 → SELECT
    - If 2–5 indicators with score ≥ 0.7 → CLARIFY
    - If all scores < 0.7 → NO_MATCH with suggested_alternatives

    ---

    **RETURN JSON:**
    {{
        "action": "SELECT" | "CLARIFY" | "NO_MATCH",
        "selected_indicator_key": 123 OR [123, 456],
        "clarification_needed": [123, 456],
        "suggested_alternatives": [123, 456, 789],
        "reasoning": "DETAILED step-by-step explanation showing how you evaluated each candidate",
        "relevance_scores": {{
            "2140": 0.3,
            "5678": 0.95
        }}
    }}

    ---
    **YOUR TASK:**
    Evaluate each candidate STRICTLY. Don't just pick the first one. Think carefully about what the user is actually asking for.
    """
        
        # Show top 50 candidates to LLM
        top_candidates = candidates[:50]
        
        candidates_text = "\n".join([
            f"[{ind['indicator_key']}] {ind['indicator_name']} (search_score: {ind.get('score', 0):.2f})"
            for ind in top_candidates
        ])
        
        prompt = f"""User Query: "{user_query}"

    Candidates:
    {candidates_text}

    **CRITICAL**: Evaluate EACH candidate carefully. Assign relevance scores. Don't just pick the first one.

    Return JSON with your evaluation:
    """
        
        # Call LLM
        response = self.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            response_format={"type": "json_object"},
            temperature=0.1,
            max_tokens=1500
        )

        logger.info(f"🔍 Raw LLM response (first 200 chars): {response[:200]}")
        
        # Clean JSON if wrapped in markdown
        response_cleaned = response.strip()
        if response_cleaned.startswith("```json"):
            response_cleaned = response_cleaned.replace("```json", "").replace("```", "").strip()
        elif response_cleaned.startswith("```"):
            response_cleaned = response_cleaned.replace("```", "").strip()
        
        result = json.loads(response_cleaned)
        
        logger.info(f"🤖 LLM Response: {json.dumps(result, indent=2)}")
        
        return result


    def format_response(
        self,
        data: List[Dict[str, Any]],
        query_context: Dict[str, Any],
        user_query: str
    ) -> str:
        """Format query results into natural language"""
        
        if not data:
            return "I couldn't find any data matching your query."
        
        # Get indicator names for context
        indicator_keys = query_context.get("indicators", [])
        indicator_names = []
        
        # Extract indicator names from data
        for record in data:
            ind_name = record.get("indicator_name")
            if ind_name and ind_name not in indicator_names:
                indicator_names.append(ind_name)
        
        system_prompt = f"""You are a healthcare data analyst. Format query results clearly and conversationally.

IMPORTANT: Always mention the indicator name(s) in your response.
Indicator(s) being analyzed: {', '.join(indicator_names) if indicator_names else 'Unknown'}

Guidelines:
- Start with direct answer mentioning the indicator name
- Highlight key insights
- Use natural language
- Be concise but informative
- Include relevant numbers
- No technical jargon
- Mention Year always if present 
- show only relvant aggergation value 
- Mention Source as : 'NACA'
- Also provide a followup question  that user might be intrested  based on data summary
- Make Answers human like 
- No need to mention count of Measurement
Example:
"For **Malaria Cases** in 2022, Nigeria recorded..."
"""
        
        data_summary = json.dumps(data[:10], indent=2, default=str)
        
        prompt = f"""User Query: "{user_query}"

Query Context: {json.dumps(query_context, indent=2)}

Data Results ({len(data)} total records):
{data_summary}

Generate a clear, conversational response that MENTIONS THE INDICATOR NAME:"""
        
        return self.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.2,
            max_tokens=2000
        )
    
    def generate_clarification_question(
        self,
        user_query: str,
        options: List[Dict[str, Any]]
    ) -> str:
        """Generate friendly clarification question"""
        
        system_prompt = """Generate a friendly clarification question listing the indicator options numbered 1-5."""
        
        options_text = "\n".join([
            f"{i+1}. {opt['indicator_name']}"
            for i, opt in enumerate(options[:5])
        ])
        
        prompt = f"""User asked: "{user_query}"

Found these matching indicators:
{options_text}

Generate a friendly clarification question:"""
        
        return self.chat_with_groq(
            prompt=prompt,
            system_prompt=system_prompt,
            temperature=0.3,
            max_tokens=300
        )