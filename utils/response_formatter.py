from typing import List, Dict, Any
import json


class ResponseFormatter:
    """Format query results for display"""
    
    @staticmethod
    def format_measurements(results: List[Dict[str, Any]], limit: int = 10) -> str:
        """Format measurement results as readable text"""
        if not results:
            return "No results found."
        
        formatted = f"Found {len(results)} measurements:\n\n"
        
        for i, record in enumerate(results[:limit]):
            formatted += f"{i+1}. {record.get('indicator_name', 'N/A')}\n"
            formatted += f"   Value: {record.get('value', 'N/A')}\n"
            formatted += f"   Date: {record.get('date', 'N/A')}\n"
            formatted += f"   Location: {record.get('facility', 'N/A')}"
            
            if record.get('province'):
                formatted += f", {record.get('province')}"
            
            formatted += "\n\n"
        
        if len(results) > limit:
            formatted += f"... and {len(results) - limit} more results\n"
        
        return formatted
    
    @staticmethod
    def format_aggregation(results: List[Dict[str, Any]]) -> str:
        """Format aggregation results"""
        if not results:
            return "No results found."
        
        formatted = f"Aggregated results ({len(results)} locations):\n\n"
        
        for i, record in enumerate(results):
            formatted += f"{i+1}. {record.get('location', 'N/A')}\n"
            formatted += f"   Total: {record.get('total_value', 0):,.0f}\n"
            formatted += f"   Average: {record.get('avg_value', 0):,.2f}\n"
            formatted += f"   Count: {record.get('measurement_count', 0)}\n\n"
        
        return formatted
    
    @staticmethod
    def format_time_series(results: List[Dict[str, Any]]) -> str:
        """Format time series results"""
        if not results:
            return "No results found."
        
        formatted = "Time series data:\n\n"
        
        for record in results:
            period = record.get('time_period', 'N/A')
            year = record.get('year', '')
            formatted += f"{year}-{period:02d}: "
            formatted += f"Avg={record.get('avg_value', 0):,.2f}, "
            formatted += f"Total={record.get('total_value', 0):,.0f}\n"
        
        return formatted
    
    @staticmethod
    def to_json(data: Any) -> str:
        """Convert data to JSON string"""
        return json.dumps(data, indent=2, default=str)