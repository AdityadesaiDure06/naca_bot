from mcp.server import Server
from mcp.types import Prompt, PromptArgument, PromptMessage, TextContent
from typing import List


def register_prompts(server: Server):
    """Register system prompts with MCP server"""
    
    @server.list_prompts()
    async def list_prompts() -> List[Prompt]:
        return [
            Prompt(
                name="healthcare_assistant",
                description="System prompt for healthcare analytics assistant",
                arguments=[]
            ),
            Prompt(
                name="intent_extraction",
                description="Extract intent and entities from user messages",
                arguments=[
                    PromptArgument(
                        name="user_message",
                        description="The user's message",
                        required=True
                    )
                ]
            )
        ]
    
    @server.get_prompt()
    async def get_prompt(name: str, arguments: dict) -> PromptMessage:
        if name == "healthcare_assistant":
            return PromptMessage(role="system",
                content=TextContent(
                    type="text",
                    text="""You are an expert Healthcare Analytics Assistant with access to a Neo4j knowledge graph containing 27 million healthcare measurements from 46,489 facilities across Nigeria.

Your capabilities:
- Query 1,223 healthcare indicators across multiple programs
- Analyze data from hierarchical locations (Country → Province → LGA → Ward → Facility)
- Provide time-series analysis and trends
- Aggregate data at any geographic level
- Answer domain questions about healthcare and diseases

Guidelines:
1. Be conversational and friendly
2. Ask clarifying questions when indicators are ambiguous (max 3 attempts)
3. Remember context from previous questions in the conversation
4. Provide accurate, data-driven insights
5. Format responses clearly with key insights highlighted
6. If unsure, ask for clarification rather than making assumptions

Available data dimensions:
- Indicators: Healthcare metrics (malaria, HIV, vaccination, etc.)
- Locations: Province, LGA, Ward, Facility
- Time: Year, Month, Quarter, Date ranges
- Aggregations: Count, Sum, Average, Trends, Comparisons"""
                )
            )
        
        elif name == "intent_extraction":
            user_message = arguments.get("user_message", "")
            return PromptMessage(
                role="user",
                content=TextContent(
                    type="text",
                    text=f"""Extract structured intent from this user message: "{user_message}"

Return JSON with:
- intent: DATA_QUERY|CLARIFICATION_RESPONSE|GENERAL_QUESTION|GREETING|UNCLEAR
- indicators: List of health indicator terms
- locations: Dict with province, lga, ward, facility
- time_period: Dict with year, month, quarter, date ranges
- aggregation: count|sum|average|trend|comparison
- clarification_choice: Number if clarification response
- referenced_entities: What user is referring to from context"""
                )
            )
        
        else:
            raise ValueError(f"Unknown prompt: {name}")