import asyncio
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent, EmbeddedResource
from typing import Any, Sequence
import json
import logging

from services.neo4j_service import Neo4jService
from mcp_server.tools.neo4j_tools import Neo4jTools
from mcp_server.tools.llm_tools import LLMTools
from mcp_server.tools.indicator_tools import IndicatorTools
from mcp_server.tools.query_tools import QueryTools
from config import get_settings

logger = logging.getLogger(__name__)
settings = get_settings()


class HealthcareMCPServer:
    """Healthcare Analytics MCP Server"""
    
    def __init__(self):
        self.server = Server("healthcare-analytics-mcp")
        
        # Initialize services
        neo4j_service = Neo4jService()
        
        # Initialize tools
        self.neo4j_tools = Neo4jTools(neo4j_service)
        self.llm_tools = LLMTools(
            groq_api_key=settings.GROQ_API_KEY,
            model=settings.GROQ_MODEL
        )
        self.indicator_tools = IndicatorTools(self.neo4j_tools, self.llm_tools)
        self.query_tools = QueryTools(self.neo4j_tools)
        
        # Register handlers
        self._register_handlers()
    
    def _register_handlers(self):
        """Register MCP tool handlers"""
        
        @self.server.list_tools()
        async def list_tools() -> list[Tool]:
            return [
                Tool(
                    name="extract_intent",
                    description="Extract structured intent from user message",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "user_message": {"type": "string"},
                            "conversation_history": {
                                "type": "array",
                                "items": {"type": "object"}
                            }
                        },
                        "required": ["user_message", "conversation_history"]
                    }
                ),
                Tool(
                    name="resolve_indicators",
                    description="Find and resolve healthcare indicators",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "search_terms": {
                                "type": "array",
                                "items": {"type": "string"}
                            },
                            "user_query": {"type": "string"},
                            "conversation_history": {
                                "type": "array",
                                "items": {"type": "object"}
                            },
                            "year": {"type": "integer"},
                            "province": {"type": "string"}
                        },
                        "required": ["search_terms", "user_query", "conversation_history"]
                    }
                ),
                Tool(
                    name="resolve_locations",
                    description="Resolve location names to exact matches",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "locations": {"type": "object"}
                        },
                        "required": ["locations"]
                    }
                ),
                Tool(
                    name="execute_query",
                    description="Execute data query against Neo4j",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "indicator_keys": {
                                "type": "array",
                                "items": {"type": "integer"}
                            },
                            "locations": {"type": "object"},
                            "time_period": {"type": "object"},
                            "aggregation": {"type": "string"}
                        },
                        "required": ["indicator_keys"]
                    }
                ),
                Tool(
                    name="format_response",
                    description="Format query results into natural language",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "data": {"type": "array"},
                            "query_context": {"type": "object"},
                            "user_query": {"type": "string"}
                        },
                        "required": ["data", "query_context", "user_query"]
                    }
                ),
                Tool(
                    name="generate_clarification",
                    description="Generate clarification question for ambiguous indicators",
                    inputSchema={
                        "type": "object",
                        "properties": {
                            "user_query": {"type": "string"},
                            "options": {"type": "array"}
                        },
                        "required": ["user_query", "options"]
                    }
                )
            ]
        
        @self.server.call_tool()
        async def call_tool(
            name: str,
            arguments: dict
        ) -> Sequence[TextContent | ImageContent | EmbeddedResource]:
            """Handle tool calls"""
            
            try:
                if name == "extract_intent":
                    result = self.llm_tools.extract_intent(
                        user_message=arguments["user_message"],
                        conversation_history=arguments["conversation_history"]
                    )
                    return [TextContent(type="text", text=json.dumps(result))]
                
                elif name == "resolve_indicators":
                    selected_keys, clarification = self.indicator_tools.resolve_indicators(
                        search_terms=arguments["search_terms"],
                        user_query=arguments["user_query"],
                        conversation_history=arguments["conversation_history"],
                        year=arguments.get("year"),
                        province=arguments.get("province")
                    )
                    
                    result = {
                        "selected_keys": selected_keys,
                        "clarification_needed": clarification
                    }
                    return [TextContent(type="text", text=json.dumps(result, default=str))]
                
                elif name == "resolve_locations":
                    result = self.indicator_tools.resolve_locations(
                        location_dict=arguments["locations"]
                    )
                    return [TextContent(type="text", text=json.dumps(result))]
                
                elif name == "execute_query":
                    result = self.query_tools.execute_query(
                        indicator_keys=arguments["indicator_keys"],
                        locations=arguments.get("locations"),
                        time_period=arguments.get("time_period"),
                        aggregation=arguments.get("aggregation")
                    )
                    return [TextContent(type="text", text=json.dumps(result, default=str))]
                
                elif name == "format_response":
                    result = self.llm_tools.format_response(
                        data=arguments["data"],
                        query_context=arguments["query_context"],
                        user_query=arguments["user_query"]
                    )
                    return [TextContent(type="text", text=result)]
                
                elif name == "generate_clarification":
                    result = self.llm_tools.generate_clarification_question(
                        user_query=arguments["user_query"],
                        options=arguments["options"]
                    )
                    return [TextContent(type="text", text=result)]
                
                else:
                    raise ValueError(f"Unknown tool: {name}")
            
            except Exception as e:
                logger.error(f"Tool execution error: {e}", exc_info=True)
                return [TextContent(type="text", text=f"Error: {str(e)}")]
    
    async def run(self):
        """Run the MCP server"""
        async with stdio_server() as (read_stream, write_stream):
            await self.server.run(
                read_stream,
                write_stream,
                self.server.create_initialization_options()
            )


async def main():
    """Main entry point"""
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )
    
    server = HealthcareMCPServer()
    await server.run()


if __name__ == "__main__":
    print("✅ MCP server starting...")

    asyncio.run(main())
    print("✅ MCP server stop...")
