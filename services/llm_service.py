from groq import Groq
from typing import List, Dict, Any, Optional
import logging
from config import get_settings
from app.models.schemas import ChatMessage, MessageRole

logger = logging.getLogger(__name__)
settings = get_settings()


class LLMService:
    def __init__(self):
        self.client = Groq(api_key=settings.GROQ_API_KEY)
        self.model = settings.GROQ_MODEL
        self.temperature = settings.GROQ_TEMPERATURE
        self.max_tokens = settings.GROQ_MAX_TOKENS
    
    def generate_response(
        self,
        messages: List[Dict[str, str]],
        temperature: Optional[float] = None,
        max_tokens: Optional[int] = None
    ) -> str:
        """Generate response from LLM"""
        try:
            response = self.client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=temperature or self.temperature,
                max_tokens=max_tokens or self.max_tokens,
                top_p=0.9,
                stream=False
            )
            return response.choices[0].message.content
        except Exception as e:
            logger.error(f"LLM generation failed: {e}")
            raise
    
    def extract_intent(self, user_message: str, conversation_history: List[ChatMessage]) -> Dict[str, Any]:
        """Extract user intent and parameters from message"""
        
        # Build conversation context
        context_messages = []
        for msg in conversation_history[-6:]:  # Last 3 exchanges
            context_messages.append({
                "role": msg.role.value,
                "content": msg.content
            })
        
        system_prompt = """You are an expert at understanding healthcare data queries. Extract the following information from user messages:

1. **Intent Type**: One of [DATA_QUERY, CLARIFICATION_RESPONSE, GENERAL_QUESTION, GREETING, UNCLEAR]
2. **Indicators**: Any health indicators mentioned (malaria, HIV, vaccination, etc.)
3. **Locations**: Any geographic locations (province, LGA, ward, facility names)
4. **Time Period**: Any time references (year, month, quarter, date ranges)
5. **Aggregation**: Type of analysis (count, average, total, trend, comparison)
6. **Entities Referenced**: If user says "same", "that", "it", extract what they're referring to from context

For CLARIFICATION_RESPONSE intent, extract:
- The choice made (number or ordinal like "first", "second", "2nd", etc.)

Return ONLY a valid JSON object with these fields:
{
    "intent": "DATA_QUERY|CLARIFICATION_RESPONSE|GENERAL_QUESTION|GREETING|UNCLEAR",
    "indicators": ["indicator1", "indicator2"],
    "locations": {"province": "name", "lga": "name", "ward": "name", "facility": "name"},
    "time_period": {"year": 2024, "month": 1, "quarter": 1, "start_date": "2024-01-01", "end_date": "2024-12-31"},
    "aggregation": "count|sum|average|trend|comparison",
    "clarification_choice": 1,
    "referenced_entities": {"indicator": "previous_indicator", "location": "previous_location"}
}

Examples:
User: "Show me malaria cases in Lagos for 2024"
{
    "intent": "DATA_QUERY",
    "indicators": ["malaria"],
    "locations": {"province": "Lagos"},
    "time_period": {"year": 2024},
    "aggregation": "count"
}

User: "second one"
{
    "intent": "CLARIFICATION_RESPONSE",
    "clarification_choice": 2
}

User: "how about 2025?"
{
    "intent": "DATA_QUERY",
    "time_period": {"year": 2025},
    "referenced_entities": {"indicator": "from_previous", "location": "from_previous"}
}"""
        
        messages = [{"role": "system", "content": system_prompt}]
        messages.extend(context_messages)
        messages.append({"role": "user", "content": user_message})
        
        response = self.generate_response(messages, temperature=0.0)
        
        try:
            import json
            # Clean response - extract JSON if wrapped in markdown
            if "```json" in response:
                response = response.split("```json")[1].split("```")[0].strip()
            elif "```" in response:
                response = response.split("```")[1].split("```")[0].strip()
            
            return json.loads(response)
        except Exception as e:
            logger.error(f"Failed to parse intent: {e}")
            return {"intent": "UNCLEAR"}
    
    def generate_clarification_question(
        self,
        indicator_matches: List[Dict[str, Any]],
        user_query: str
    ) -> str:
        """Generate a natural clarification question"""
        
        system_prompt = """You are a helpful healthcare assistant. The user's query matched multiple indicators.
Generate a friendly, conversational clarification question asking which indicator they meant.
List the options numbered 1-5 with clear, concise descriptions."""
        
        indicators_text = "\n".join([
            f"{i+1}. {ind['indicator_name']}"
            for i, ind in enumerate(indicator_matches[:5])
        ])
        
        user_prompt = f"""User asked: "{user_query}"

I found these matching indicators:
{indicators_text}

Generate a friendly clarification question asking which one they meant."""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        return self.generate_response(messages, temperature=0.3)
    
    def format_data_response(
        self,
        data: List[Dict[str, Any]],
        query_context: Dict[str, Any],
        user_query: str
    ) -> str:
        """Format data results into natural language"""
        
        if not data:
            return "I couldn't find any data matching your query. Could you try rephrasing or specifying different criteria?"
        
        system_prompt = """You are a healthcare data analyst. Format query results into clear, conversational responses.
- Start with a direct answer to the user's question
- Present key insights prominently
- Use natural language, not technical jargon
- Keep responses concise but informative
- Include relevant numbers and comparisons
- If showing multiple data points, organize them clearly"""
        
        # Convert data to readable format
        import json
        data_summary = json.dumps(data[:10], indent=2, default=str)  # Limit to first 10 for context
        
        user_prompt = f"""User Query: "{user_query}"

Query Context: {json.dumps(query_context, indent=2)}

Data Results ({len(data)} total records):
{data_summary}

Generate a natural, conversational response summarizing these results."""
        
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ]
        
        return self.generate_response(messages, temperature=0.2, max_tokens=1000)

    def select_best_indicator(
        self,
        user_query: str,
        indicator_candidates: List[Dict[str, Any]],
        conversation_history: List[ChatMessage],
        max_candidates: int = 10
    ) -> Dict[str, Any]:
        """Use LLM to select the most appropriate indicator from candidates"""
        
        # Limit candidates to avoid token limits
        top_candidates = indicator_candidates[:max_candidates]
        
        # Build conversation context
        context_messages = []
        for msg in conversation_history[-4:]:  # Last 2 exchanges
            context_messages.append({
                "role": msg.role.value,
                "content": msg.content
            })
        
        system_prompt = """You are an expert at selecting the most relevant healthcare indicator based on user queries.

Your task:
1. Analyze the user's query to understand what data they want
2. Review the candidate indicators
3. Select the SINGLE MOST APPROPRIATE indicator
4. If multiple indicators are equally good, select up to 5 for clarification

Return ONLY a JSON object:
{
    "action": "SELECT" or "CLARIFY",
    "selected_indicator_key": 123,  // if action is SELECT
    "clarification_needed": [123, 456, 789],  // if action is CLARIFY (max 5)
    "reasoning": "Why this/these indicator(s) were chosen"
}

Guidelines:
- "malaria cases" likely means total confirmed cases or case counts
- "malaria testing" means RDT or test-related indicators  
- "malaria treatment" means treatment/ACT-related indicators
- Prefer indicators with "cases", "confirmed", "positive" for case queries
- Prefer count/number indicators over percentages for "how many" queries
- Prefer percentage indicators for "what percentage" queries
- If user query is specific (mentions exact indicator name), match exactly
- Consider data_count - prefer indicators with more data available"""
        
        # Format candidates
        candidates_text = "\n\n".join([
            f"**Indicator {i+1}:**\n"
            f"- Key: {ind['indicator_key']}\n"
            f"- Name: {ind['indicator_name']}\n"
            f"- Aliases: {', '.join(ind.get('aliases', [])[:3])}\n"
            f"- Score: {ind.get('score', 0):.2f}\n"
            f"- Available Data Points: {ind.get('data_count', 0)}"
            for i, ind in enumerate(top_candidates)
        ])
        
        user_prompt = f"""User Query: "{user_query}"

Candidate Indicators:
{candidates_text}

Select the most appropriate indicator(s)."""
        
        messages = [
            {"role": "system", "content": system_prompt}
        ]
        messages.extend(context_messages)
        messages.append({"role": "user", "content": user_prompt})
        
        response = self.generate_response(messages, temperature=0.0, max_tokens=500)
        
        try:
            import json
            # Clean response
            if "```json" in response:
                response = response.split("```json")[1].split("```")[0].strip()
            elif "```" in response:
                response = response.split("```")[1].split("```")[0].strip()
            
            result = json.loads(response)
            return result
        except Exception as e:
            logger.error(f"Failed to parse LLM indicator selection: {e}")
            # Fallback to top match
            return {
                "action": "SELECT",
                "selected_indicator_key": top_candidates[0]['indicator_key'],
                "reasoning": "Automatic selection based on highest score"
            }
