from typing import List, Dict, Any, Optional
from services.neo4j_service import Neo4jService
from difflib import SequenceMatcher
import logging

logger = logging.getLogger(__name__)


class IndicatorSearchTools:
    """Advanced indicator search and matching tools"""
    
    def __init__(self, neo4j_service: Neo4jService):
        self.neo4j = neo4j_service
    
    def fuzzy_search_indicators(
        self,
        search_term: str,
        threshold: float = 0.6,
        limit: int = 20
    ) -> List[Dict[str, Any]]:
        """Fuzzy search for indicators"""
        
        # First try full-text search
        fulltext_results = self.neo4j.search_indicators_fulltext(search_term, limit=50)
        
        # Calculate similarity scores
        enhanced_results = []
        for result in fulltext_results:
            # Calculate fuzzy match score
            name_similarity = SequenceMatcher(
                None,
                search_term.lower(),
                result['indicator_name'].lower()
            ).ratio()
            
            # Check aliases
            alias_similarities = [
                SequenceMatcher(None, search_term.lower(), alias.lower()).ratio()
                for alias in result.get('aliases', [])
            ]
            
            max_alias_similarity = max(alias_similarities) if alias_similarities else 0
            
            # Use best match
            best_similarity = max(name_similarity, max_alias_similarity, result['score'])
            
            if best_similarity >= threshold:
                enhanced_results.append({
                    **result,
                    'fuzzy_score': best_similarity,
                    'match_type': 'name' if name_similarity >= max_alias_similarity else 'alias'
                })
        
        # Sort by fuzzy score
        enhanced_results.sort(key=lambda x: x['fuzzy_score'], reverse=True)
        
        return enhanced_results[:limit]
    
    def search_by_program(
        self,
        program_id: int,
        search_term: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """Search indicators within a specific program"""
        
        where_clauses = ["i.program_id = $program_id"]
        params = {"program_id": program_id}
        
        if search_term:
            where_clauses.append(
                "(toLower(i.indicator_name) CONTAINS toLower($search_term) OR "
                "any(alias IN i.aliases WHERE toLower(alias) CONTAINS toLower($search_term)))"
            )
            params["search_term"] = search_term
        
        where_clause = " AND ".join(where_clauses)
        
        query = f"""
        MATCH (i:Indicator)
        WHERE {where_clause}
        RETURN i.indicator_key as indicator_key,
               i.indicator_name as indicator_name,
               i.program_id as program_id,
               i.aliases as aliases
        ORDER BY i.indicator_name
        """
        
        return self.neo4j.execute_query(query, params)
    
    def get_indicator_details(self, indicator_key: int) -> Optional[Dict[str, Any]]:
        """Get full details for an indicator"""
        
        query = """
        MATCH (i:Indicator {indicator_key: $indicator_key})
        OPTIONAL MATCH (i)-[:BELONGS_TO_PROGRAM]->(p:Program)
        RETURN i.indicator_key as indicator_key,
               i.indicator_name as indicator_name,
               i.program_id as program_id,
               i.aliases as aliases,
               p.program_name as program_name,
               i.created_at as created_at
        """
        
        results = self.neo4j.execute_query(query, {"indicator_key": indicator_key})
        return results[0] if results else None
    
    def get_related_indicators(
        self,
        indicator_key: int,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get indicators from the same program"""
        
        query = """
        MATCH (i:Indicator {indicator_key: $indicator_key})-[:BELONGS_TO_PROGRAM]->(p:Program)
        MATCH (related:Indicator)-[:BELONGS_TO_PROGRAM]->(p)
        WHERE related.indicator_key <> $indicator_key
        RETURN related.indicator_key as indicator_key,
               related.indicator_name as indicator_name,
               related.program_id as program_id,
               related.aliases as aliases
        ORDER BY related.indicator_name
        LIMIT $limit
        """
        
        return self.neo4j.execute_query(
            query,
            {"indicator_key": indicator_key, "limit": limit}
        )
    
    def search_by_keywords(
        self,
        keywords: List[str],
        match_all: bool = False
    ) -> List[Dict[str, Any]]:
        """Search indicators by multiple keywords"""
        
        results_by_keyword = {}
        
        for keyword in keywords:
            keyword_results = self.fuzzy_search_indicators(keyword, threshold=0.5)
            for result in keyword_results:
                key = result['indicator_key']
                if key not in results_by_keyword:
                    results_by_keyword[key] = {
                        **result,
                        'matched_keywords': []
                    }
                results_by_keyword[key]['matched_keywords'].append(keyword)
        
        # Filter based on match_all
        final_results = []
        for result in results_by_keyword.values():
            if match_all:
                if len(result['matched_keywords']) == len(keywords):
                    final_results.append(result)
            else:
                final_results.append(result)
        
        # Sort by number of matched keywords and score
        final_results.sort(
            key=lambda x: (len(x['matched_keywords']), x['fuzzy_score']),
            reverse=True
        )
        
        return final_results
    
    def get_all_programs(self) -> List[Dict[str, Any]]:
        """Get all available programs"""
        
        query = """
        MATCH (p:Program)
        OPTIONAL MATCH (i:Indicator)-[:BELONGS_TO_PROGRAM]->(p)
        RETURN p.program_id as program_id,
               p.program_name as program_name,
               count(i) as indicator_count
        ORDER BY p.program_name
        """
        
        return self.neo4j.execute_query(query)