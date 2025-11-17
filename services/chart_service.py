# services/chart_service.py
import matplotlib
matplotlib.use('Agg')  # Non-interactive backend
import matplotlib.pyplot as plt
import seaborn as sns
import pandas as pd
import numpy as np
from typing import List, Dict, Optional, Any
import io
import base64
import logging
from concurrent.futures import ThreadPoolExecutor
import json

logger = logging.getLogger(__name__)

# Set style
sns.set_style("whitegrid")
plt.rcParams['figure.facecolor'] = 'white'
plt.rcParams['axes.facecolor'] = 'white'


class ChartService:
    """Service for generating charts based on data and user queries"""
    
    def __init__(self, llm_tools=None):
        self.llm_tools = llm_tools
        self.executor = ThreadPoolExecutor(max_workers=2)
    
    def format_axis_value(self, value: float) -> str:
        """Format axis values in K, M, B format (integers only)"""
        abs_val = abs(value)
        
        if abs_val >= 1_000_000_000:
            return f'{value/1_000_000_000:.1f}B'
        elif abs_val >= 1_000_000:
            return f'{value/1_000_000:.1f}M'
        elif abs_val >= 1_000:
            return f'{value/1_000:.1f}K'
        else:
            return f'{int(value)}'  # Integer format for small values
    
    def analyze_chart_need(self, user_query: str, data: List[Dict], query_context: Dict) -> Dict[str, Any]:
        """
        Use LLM to determine if a chart should be generated and what type
        """
        if not self.llm_tools or not data:
            return {"should_generate": False}
        
        # Quick heuristics for common patterns
        query_lower = user_query.lower()
        
        # Explicit chart requests
        chart_keywords = {
            'bar chart': 'bar',
            'bar graph': 'bar',
            'line chart': 'line',
            'line graph': 'line',
            'trend': 'line',
            'over time': 'line',
            'comparison': 'bar',
            'compare': 'bar',
            'pie chart': 'pie',
            'distribution': 'bar',
            'visualize': 'auto',
            'plot': 'auto',
            'graph': 'auto',
            'chart': 'auto'
        }
        
        for keyword, chart_type in chart_keywords.items():
            if keyword in query_lower:
                return {
                    "should_generate": True,
                    "chart_type": chart_type,
                    "reason": f"User explicitly requested '{keyword}'",
                    "confidence": "high"
                }
        
        # Data-based heuristics
        data_length = len(data)
        has_time_series = any('year' in str(d.keys()).lower() or 'time_period' in str(d.keys()).lower() for d in data)
        has_locations = len(set(d.get('location', d.get('province', '')) for d in data)) > 1
        
        # Auto-generate for time series or comparisons
        if data_length >= 3:
            if has_time_series:
                return {
                    "should_generate": True,
                    "chart_type": "line",
                    "reason": "Time series data detected",
                    "confidence": "high"
                }
            elif has_locations and data_length <= 10:
                return {
                    "should_generate": True,
                    "chart_type": "bar",
                    "reason": "Multiple locations comparison",
                    "confidence": "medium"
                }
        
        # Use LLM for nuanced decision
        return self._llm_analyze_chart_need(user_query, data, query_context)
    
    def _llm_analyze_chart_need(self, user_query: str, data: List[Dict], query_context: Dict) -> Dict[str, Any]:
        """Use LLM to decide if chart is needed"""
        
        system_prompt = """You are a data visualization expert. Analyze if a chart would enhance the response.

Consider:
1. User's explicit request for visualization
2. Data structure (time series, comparisons, single value)
3. Whether visualization adds value

Response JSON:
{
    "should_generate": true/false,
    "chart_type": "line" | "bar" | "pie" | "none",
    "reason": "explanation",
    "confidence": "high" | "medium" | "low"
}

Chart types:
- line: Time series, trends over years/months
- bar: Comparisons across locations, categories (≤15 items)
- pie: Proportions, percentages (≤8 items)
- none: Single values, text-only responses"""
        
        # Sample data for analysis
        sample_size = min(5, len(data))
        data_sample = data[:sample_size]
        
        prompt = f"""User Query: "{user_query}"

Query Context:
- Indicators: {query_context.get('indicator_names', [])}
- Time Period: {query_context.get('time_period', {})}
- Locations: {query_context.get('locations', {})}

Data Sample ({len(data)} total rows):
{json.dumps(data_sample, indent=2)}

Should a chart be generated?"""
        
        try:
            response = self.llm_tools.chat_with_groq(
                prompt=prompt,
                system_prompt=system_prompt,
                response_format={"type": "json_object"},
                temperature=0.2
            )
            
            result = json.loads(response)
            logger.info(f"📊 Chart decision: {result.get('should_generate')} - {result.get('reason')}")
            return result
        
        except Exception as e:
            logger.error(f"LLM chart analysis failed: {e}")
            return {"should_generate": False}
    
    def generate_chart(self, data: List[Dict], chart_type: str, query_context: Dict, 
                      user_query: str) -> Optional[str]:
        """
        Generate chart and return base64 encoded image with data URI prefix
        """
        try:
            if not data:
                return None
            
            df = pd.DataFrame(data)
            
            # Auto-detect best chart type if 'auto'
            if chart_type == 'auto':
                chart_type = self._auto_select_chart_type(df, query_context)
            
            # Generate appropriate chart
            if chart_type == 'line':
                return self._generate_line_chart(df, query_context, user_query)
            elif chart_type == 'bar':
                return self._generate_bar_chart(df, query_context, user_query)
            elif chart_type == 'pie':
                return self._generate_pie_chart(df, query_context)
            else:
                return None
        
        except Exception as e:
            logger.error(f"Chart generation failed: {e}", exc_info=True)
            return None
    
    def _auto_select_chart_type(self, df: pd.DataFrame, query_context: Dict) -> str:
        """Auto-select best chart type based on data structure"""
        
        # Check for time columns
        time_cols = [col for col in df.columns if col.lower() in ['year', 'month', 'date', 'time_period']]
        
        # Check for location columns
        location_cols = [col for col in df.columns if col.lower() in ['location', 'province', 'district', 'ward', 'facility', 'country']]
        
        if time_cols and len(df) >= 3:
            return 'line'
        elif location_cols and len(df) <= 15:
            return 'bar'
        elif len(df) <= 8:
            return 'pie'
        else:
            return 'bar'
    
    def _determine_value_column(self, df: pd.DataFrame, user_query: str) -> str:
        """Determine which value column to use based on user query"""
        query_lower = user_query.lower()
        
        # Check for percentage/rate/average keywords
        avg_keywords = ['%', 'percent', 'percentage', 'rate', 'average', 'avg', 'mean']
        if any(keyword in query_lower for keyword in avg_keywords):
            if 'avg_value' in df.columns:
                return 'avg_value'
        
        # Default to total_value
        if 'total_value' in df.columns:
            return 'total_value'
        
        # Fallback to any value column
        value_cols = [col for col in df.columns if 'value' in col.lower()]
        return value_cols[0] if value_cols else df.columns[-1]
    
    def _generate_line_chart(self, df: pd.DataFrame, query_context: Dict, user_query: str) -> str:
        """Generate line chart for time series data"""

        fig, ax = plt.subplots(figsize=(12, 6))

        # Determine value column
        value_col = self._determine_value_column(df, user_query)

        # Handle combined year + time_period data
        if 'year' in df.columns and 'time_period' in df.columns:
            df['time_index'] = df['year'].astype(int).astype(str) + '-' + df['time_period'].astype(int).astype(str).str.zfill(2)
            df['sort_key'] = df['year'] * 100 + df['time_period']
            df = df.sort_values('sort_key')
            time_col = 'time_index'
            x_label = 'Year-Month'
        elif 'time_period' in df.columns:
            time_col = 'time_period'
            x_label = 'Month'
            df[time_col] = pd.to_numeric(df[time_col], errors='coerce')
            df = df.sort_values(by=time_col)
        elif 'year' in df.columns:
            time_col = 'year'
            x_label = 'Year'
            df[time_col] = pd.to_numeric(df[time_col], errors='coerce')
            df = df.sort_values(by=time_col)
        else:
            time_col = next((col for col in df.columns if col.lower() in ['month', 'date', 'time']), None)
            if not time_col:
                time_col = df.columns[0]
            x_label = time_col.replace('_', ' ').title()
            df[time_col] = pd.to_numeric(df[time_col], errors='coerce')
            df = df.sort_values(by=time_col)

        # Check if multiple series (e.g., multiple locations)
        location_col = next((col for col in df.columns if col.lower() in ['location', 'province', 'district']), None)

        if location_col and df[location_col].nunique() > 1 and df[location_col].nunique() <= 5:
            # Multiple lines
            for location in df[location_col].unique():
                location_data = df[df[location_col] == location]
                ax.plot(
                    range(len(location_data)),
                    location_data[value_col],
                    marker='o',
                    linewidth=2,
                    label=location
                )
            ax.set_xticks(range(len(df)))
            ax.set_xticklabels(df[time_col], rotation=45, ha='right')
            ax.legend()
        else:
            # Single line
            ax.plot(
                range(len(df)),
                df[value_col],
                marker='o',
                linewidth=2.5,
                color='#2E86AB',
                markersize=8
            )
            
            # Set x-axis labels
            ax.set_xticks(range(len(df)))
            if 'year' in df.columns and 'time_period' in df.columns:
                labels = df[time_col].tolist()
                ax.set_xticklabels([labels[i] if i % 3 == 0 else '' for i in range(len(labels))], rotation=45, ha='right')
            else:
                ax.set_xticklabels(df[time_col], rotation=0)

        # Format y-axis
        ax.yaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: self.format_axis_value(x)))

        # Labels
        indicator_name = query_context.get('indicator_names', ['Indicator'])[0] if query_context.get('indicator_names') else 'Value'

        ax.set_xlabel(x_label, fontsize=12, fontweight='bold')

        if value_col == 'avg_value':
            y_label = f'{indicator_name} (Average)'
        else:
            y_label = f'{indicator_name} (Total)'
        ax.set_ylabel(y_label, fontsize=12, fontweight='bold')

        ax.set_title(f'{indicator_name} Over Time', fontsize=14, fontweight='bold', pad=20)

        ax.grid(True, alpha=0.3)
        plt.tight_layout()

        return self._fig_to_base64(fig)

    def _generate_bar_chart(self, df: pd.DataFrame, query_context: Dict, user_query: str) -> str:
        """Generate bar chart for comparisons"""
        
        fig, ax = plt.subplots(figsize=(12, 7))
        
        # Determine value column
        value_col = self._determine_value_column(df, user_query)
        
        # Find category column
        category_col = None
        
        for col in df.columns:
            if col.lower() in ['location', 'province', 'district', 'ward', 'facility', 'country', 'region']:
                category_col = col
                break
        
        if not category_col:
            if 'time_period' in df.columns:
                category_col = 'time_period'
            elif 'year' in df.columns:
                category_col = 'year'
            else:
                for col in df.columns:
                    if col not in [value_col, 'indicator_name', 'measurement_count', 'min_value', 'max_value']:
                        category_col = col
                        break
        
        if not category_col:
            category_col = df.columns[0]
        
        # Limit to top 15 items
        if len(df) > 15:
            df = df.nlargest(15, value_col)
        
        # Sort by value
        df_sorted = df.sort_values(by=value_col, ascending=True)
        
        # Create horizontal bar chart
        bars = ax.barh(df_sorted[category_col].astype(str), df_sorted[value_col])
        
        # Color gradient
        colors = plt.cm.Blues(np.linspace(0.5, 0.9, len(bars)))
        for bar, color in zip(bars, colors):
            bar.set_color(color)
        
        # Format x-axis
        ax.xaxis.set_major_formatter(plt.FuncFormatter(lambda x, p: self.format_axis_value(x)))
        
        # Labels
        indicator_name = query_context.get('indicator_names', ['Indicator'])[0] if query_context.get('indicator_names') else 'Value'
        
        if value_col == 'avg_value':
            x_label = f'{indicator_name} (Average)'
        else:
            x_label = f'{indicator_name} (Total)'
        ax.set_xlabel(x_label, fontsize=12, fontweight='bold')
        
        y_label = 'Month' if category_col == 'time_period' else category_col.replace('_', ' ').title()
        ax.set_ylabel(y_label, fontsize=12, fontweight='bold')
        
        title = f'{indicator_name} by {y_label}'
        ax.set_title(title, fontsize=14, fontweight='bold', pad=20)
        
        ax.grid(True, alpha=0.3, axis='x')
        plt.tight_layout()
        
        return self._fig_to_base64(fig)
    
    def _generate_pie_chart(self, df: pd.DataFrame, query_context: Dict) -> str:
        """Generate pie chart for proportions"""
        
        fig, ax = plt.subplots(figsize=(10, 8))
        
        # Find category and value columns
        value_col = next((col for col in df.columns if col.lower() in ['value', 'indicator_value', 'total', 'count', 'total_value']), None)
        category_col = next((col for col in df.columns if col.lower() in ['location', 'province', 'category', 'type']), None)
        
        if not category_col:
            category_col = df.columns[0]
        if not value_col:
            value_col = df.columns[-1]
        
        # Limit to top 8
        if len(df) > 8:
            df_top = df.nlargest(8, value_col)
            other_sum = df[~df[category_col].isin(df_top[category_col])][value_col].sum()
            if other_sum > 0:
                other_row = pd.DataFrame([{category_col: 'Others', value_col: other_sum}])
                df = pd.concat([df_top, other_row], ignore_index=True)
            else:
                df = df_top
        
        # Create pie chart
        colors = plt.cm.Set3(np.linspace(0, 1, len(df)))
        wedges, texts, autotexts = ax.pie(
            df[value_col],
            labels=df[category_col],
            autopct=lambda pct: f'{pct:.1f}%' if pct > 3 else '',
            colors=colors,
            startangle=90
        )
        
        # Style
        for text in texts:
            text.set_fontsize(10)
            text.set_fontweight('bold')
        
        for autotext in autotexts:
            autotext.set_color('white')
            autotext.set_fontsize(9)
            autotext.set_fontweight('bold')
        
        indicator_name = query_context.get('indicator_names', ['Indicator'])[0] if query_context.get('indicator_names') else 'Distribution'
        ax.set_title(f'{indicator_name} Distribution', fontsize=13, fontweight='bold', pad=15)
        
        plt.tight_layout()
        
        return self._fig_to_base64(fig)
        
    def _fig_to_base64(self, fig) -> str:
        """Convert matplotlib figure to base64 string WITHOUT data URI prefix"""
        try:
            buffer = io.BytesIO()
            fig.savefig(buffer, format='png', dpi=150, bbox_inches='tight', facecolor='white', edgecolor='none')
            plt.close(fig)
            buffer.seek(0)
            
            # Encode to base64
            image_bytes = buffer.read()
            image_base64 = base64.b64encode(image_bytes).decode('utf-8')
            
            # ✅ Return ONLY base64 string (no data URI prefix)
            # The prefix will be added by frontend if needed
            return image_base64
        except Exception as e:
            logger.error(f"Error converting figure to base64: {e}")
            plt.close(fig)
            return None
    async def generate_chart_async(self, data: List[Dict], user_query: str, 
                                query_context: Dict) -> Optional[str]:
        """
        Async wrapper for chart generation (runs in thread pool)
        Returns the base64 image string directly (WITHOUT data URI prefix)
        """
        try:
            # Analyze if chart is needed
            analysis = self.analyze_chart_need(user_query, data, query_context)
            
            if not analysis.get('should_generate'):
                logger.info(f"📊 No chart needed: {analysis.get('reason')}")
                return None
            
            chart_type = analysis.get('chart_type', 'bar')
            
            # Determine value field based on query
            query_lower = user_query.lower()
            if any(keyword in query_lower for keyword in ["%", "percent", "percentage", "rate", "average", "avg", "mean"]):
                value_field = "avg_value"
            else:
                value_field = "total_value"

            query_context["value_field"] = value_field

            # Drop irrelevant fields
            drop_fields = {"measurement_count", "min_value", "max_value", "indicator_name"}
            drop_fields.add("avg_value" if value_field == "total_value" else "total_value")

            data = [
                {k: v for k, v in row.items() if k not in drop_fields}
                for row in data
            ]

            # Generate chart in thread pool
            import asyncio
            loop = asyncio.get_event_loop()
            chart_base64 = await loop.run_in_executor(
                self.executor,
                self.generate_chart,
                data, chart_type, query_context, user_query
            )
            
            if chart_base64:
                logger.info(f"✅ Generated {chart_type} chart ({value_field})")
                # Return ONLY the base64 string (no data URI prefix)
                return chart_base64
            else:
                logger.warning("Chart generation returned None")
                return None
        
        except Exception as e:
            logger.error(f"Async chart generation failed: {e}", exc_info=True)
            return None


# Singleton instance
_chart_service_instance = None

def get_chart_service(llm_tools=None):
    """Get or create ChartService singleton"""
    global _chart_service_instance
    if _chart_service_instance is None:
        _chart_service_instance = ChartService(llm_tools)
    return _chart_service_instance