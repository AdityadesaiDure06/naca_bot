#indicator_tools
from typing import List, Dict, Any, Optional, Tuple
from mcp_server.tools.neo4j_tools import Neo4jTools
from mcp_server.tools.llm_tools import LLMTools
import logging

logger = logging.getLogger(__name__)


class IndicatorTools:
    """High-level indicator resolution tools"""
    
    def __init__(self, neo4j_tools: Neo4jTools, llm_tools: LLMTools):
        self.neo4j_tools = neo4j_tools
        self.llm = llm_tools
    def resolve_indicators(
        self,
        search_terms: List[str],
        user_query: str,
        conversation_history: List[Dict[str, str]],
        year: Optional[int] = None,
        locations: Optional[Dict[str, str]] = None,
        program_ids: Optional[List[int]] = None,
        context_indicator_keys: Optional[List[int]] = None  # ✅ NEW PARAMETER
    ) -> Tuple[Optional[List[int]], Optional[List[Dict[str, Any]]]]:
        """
        Two-stage indicator resolution with strict relevance filtering
        """
        logger.info("=" * 100)
        logger.info(f"⚡ RESOLVE_INDICATORS STARTED")
        logger.info(f"   Query: '{user_query}'")
        logger.info(f"   Search Terms: {search_terms}")
        logger.info(f"   Context Keys: {context_indicator_keys}")
        logger.info("=" * 100)
    
        if context_indicator_keys and len(context_indicator_keys) > 0:
            logger.info(f"=" * 100)
            logger.info(f"♻️ USING CONTEXT INDICATOR KEYS (no search needed)")
            logger.info(f"   Keys: {context_indicator_keys}")
            logger.info(f"=" * 100)
            return (context_indicator_keys, None)

        # ✅ PRIORITY 1: Direct indicator extraction from query
        # BUT ONLY if it's an explicit user request, NOT from context appending
        if (
            "indicator:" in user_query.lower() and
            "(indicator:" not in user_query.lower()  # ✅ NEW: Exclude context-appended queries
        ):
            indicator_part = user_query.split("indicator:")[1].split(",")[0].strip()
            
            if indicator_part:
                logger.info(f"⚡ User explicitly specified indicator: '{indicator_part}'")
                
                try:
                    candidates = self.neo4j_tools.search_indicators(
                        search_term=indicator_part,
                        year=year,
                        locations=locations,
                        program_ids=program_ids,
                        limit=200
                    )
                    if candidates:
                        logger.info(f"✅ Direct match found: [{candidates[0]['indicator_key']}] {candidates[0]['indicator_name']}")
                        return ([candidates[0]['indicator_key']], None)
                    else:
                        logger.warning("❌ No indicators found for direct indicator search")
                        return (None, None)
                except Exception as e:
                    logger.error(f"❌ Error in direct indicator extraction: {e}")
                    return (None, None)

        if not search_terms:
            logger.warning("❌ No search terms provided")
            return (None, None)
        
        
        combined_search = " ".join(search_terms)
        logger.info(f"🔍 Searching: '{combined_search}' (year={year}, locations={locations}, programs={program_ids})")
        
        # Search for candidates
        try:
            candidates = self.neo4j_tools.search_indicators(
                search_term=combined_search,
                year=year,
                locations=locations,
                program_ids=program_ids,
                limit=200
            )
        except Exception as e:
            logger.error(f"❌ Search failed: {e}")
            return (None, None)
        
        if not candidates:
            logger.warning("❌ No indicators found with these filters")
            return (None, None)
        
        logger.info(f"✅ Found {len(candidates)} indicator candidates")
        
        # Log top 10 candidates
        logger.info("=" * 100)
        logger.info(f"📋 TOP 10 CANDIDATES FOR QUERY: '{user_query}'")
        logger.info("=" * 100)
        for i, c in enumerate(candidates[:10]):
            logger.info(f"   {i+1}. [{c['indicator_key']}] {c['indicator_name']} (score: {c.get('score', 0):.3f})")
        logger.info("=" * 100)
        
        # ✅ MANDATORY: Always invoke LLM for selection
        logger.info("=" * 100)
        logger.info(f"🤖 INVOKING LLM FOR INDICATOR SELECTION")
        logger.info(f"   Sending {min(len(candidates), 75)} candidates to LLM")
        logger.info("=" * 100)
        
        llm_result = None
        llm_error = None
        
        try:
            # Call LLM with top 75 candidates
            llm_result = self.llm.select_best_indicator(
                user_query=user_query,
                candidates=candidates[:75],  # Increased from 50 to 75
                conversation_history=[]
            )
            
            logger.info("=" * 100)
            logger.info("✅ LLM CALL SUCCESSFUL")
            logger.info("=" * 100)
            
        except Exception as e:
            llm_error = e
            logger.error("=" * 100)
            logger.error("❌ LLM CALL FAILED!")
            logger.error(f"   Error Type: {type(e).__name__}")
            logger.error(f"   Error Message: {str(e)}")
            logger.error("=" * 100)
            
            # Log full traceback
            import traceback
            logger.error("Full Traceback:")
            logger.error(traceback.format_exc())
            logger.error("=" * 100)
        
        # Handle LLM failure
        if llm_error or not llm_result:
            logger.warning("⚠️ LLM failed - returning nearest matches as clarification options")
            
            nearest_options = [
                {
                    "index": idx + 1,
                    "indicator_key": c['indicator_key'],
                    "indicator_name": c['indicator_name'],
                    "program_id": c.get('program_id'),
                    "score": c.get('score', 0),
                    "is_nearest": True
                }
                for idx, c in enumerate(candidates[:10])
            ]
            
            return (None, nearest_options)
        
        # ✅ LLM succeeded - log and validate response
        logger.info("=" * 100)
        logger.info("🤖 LLM RESPONSE:")
        logger.info("=" * 100)
        
        # Validate LLM response structure
        if not isinstance(llm_result, dict):
            logger.error(f"❌ LLM returned invalid type: {type(llm_result)}")
            logger.error(f"   Response: {llm_result}")
            
            # Return nearest matches
            return (None, [
                {
                    "index": idx + 1,
                    "indicator_key": c['indicator_key'],
                    "indicator_name": c['indicator_name'],
                    "program_id": c.get('program_id'),
                    "score": c.get('score', 0),
                    "is_nearest": True
                }
                for idx, c in enumerate(candidates[:10])
            ])
        
        # Log full LLM response
        action = llm_result.get("action")
        selected_key = llm_result.get("selected_indicator_key")
        reasoning = llm_result.get("reasoning")
        relevance_scores = llm_result.get("relevance_scores")
        
        logger.info(f"   Action: {action}")
        logger.info(f"   Selected Key(s): {selected_key}")
        logger.info(f"   Reasoning: {reasoning}")
        
        if relevance_scores:
            logger.info(f"   Relevance Scores:")
            for key, score in list(relevance_scores.items())[:5]:
                logger.info(f"      [{key}]: {score}")
        
        logger.info("=" * 100)
        
        # Process LLM action
        if action == "SELECT":
            logger.info("📍 Processing SELECT action")
            
            if not selected_key:
                logger.error("❌ SELECT action but no selected_indicator_key!")
                logger.error(f"   Full LLM result: {llm_result}")
                
                # Return nearest matches
                return (None, [
                    {
                        "index": idx + 1,
                        "indicator_key": c['indicator_key'],
                        "indicator_name": c['indicator_name'],
                        "program_id": c.get('program_id'),
                        "score": c.get('score', 0),
                        "is_nearest": True
                    }
                    for idx, c in enumerate(candidates[:10])
                ])
            
            # Flatten nested lists if needed
            if isinstance(selected_key, list):
                flat_keys = []
                for item in selected_key:
                    if isinstance(item, list):
                        flat_keys.extend(item)
                    else:
                        flat_keys.append(item)
                
                logger.info(f"✅ LLM selected {len(flat_keys)} indicators: {flat_keys}")
                
                # Validate each selected key exists in candidates
                valid_keys = []
                for key in flat_keys:
                    selected_ind = next((c for c in candidates if c['indicator_key'] == key), None)
                    if selected_ind:
                        logger.info(f"   ✓ [{key}] {selected_ind['indicator_name']}")
                        valid_keys.append(key)
                    else:
                        logger.warning(f"   ⚠️ Key {key} not found in candidates!")
                
                if not valid_keys:
                    logger.error("❌ No valid keys found after validation!")
                    return (None, [
                        {
                            "index": idx + 1,
                            "indicator_key": c['indicator_key'],
                            "indicator_name": c['indicator_name'],
                            "program_id": c.get('program_id'),
                            "score": c.get('score', 0),
                            "is_nearest": True
                        }
                        for idx, c in enumerate(candidates[:10])
                    ])
                
                logger.info(f"=" * 100)
                logger.info(f"✅ RETURNING SELECTED INDICATORS: {valid_keys}")
                logger.info(f"=" * 100)
                
                return (valid_keys, None)
            
            else:
                # Single indicator selected
                logger.info(f"✅ LLM selected single indicator: {selected_key}")
                
                # Validate it exists in candidates
                selected_ind = next((c for c in candidates if c['indicator_key'] == selected_key), None)
                
                if selected_ind:
                    logger.info(f"   ✓ [{selected_key}] {selected_ind['indicator_name']}")
                    logger.info(f"=" * 100)
                    logger.info(f"✅ RETURNING SELECTED INDICATOR: [{selected_key}]")
                    logger.info(f"=" * 100)
                    return ([selected_key], None)
                else:
                    logger.error(f"   ❌ Selected key {selected_key} NOT found in candidates!")
                    logger.error(f"   Available keys: {[c['indicator_key'] for c in candidates[:10]]}")
                    
                    # Return nearest matches
                    return (None, [
                        {
                            "index": idx + 1,
                            "indicator_key": c['indicator_key'],
                            "indicator_name": c['indicator_name'],
                            "program_id": c.get('program_id'),
                            "score": c.get('score', 0),
                            "is_nearest": True
                        }
                        for idx, c in enumerate(candidates[:10])
                    ])
        
        elif action == "CLARIFY":
            logger.info("📍 Processing CLARIFY action")
            
            clarification_keys = llm_result.get("clarification_needed", [])
            
            if not clarification_keys:
                logger.warning("⚠️ CLARIFY action but no clarification_needed keys!")
                clarification_keys = [c['indicator_key'] for c in candidates[:5]]
            
            logger.info(f"   Clarification keys: {clarification_keys}")
            
            options = []
            for idx, c in enumerate(candidates):
                if c['indicator_key'] in clarification_keys:
                    options.append({
                        "index": len(options) + 1,
                        "indicator_key": c['indicator_key'],
                        "indicator_name": c['indicator_name'],
                        "program_id": c.get('program_id'),
                        "score": c.get('score', 0)
                    })
            
            if not options:
                logger.warning("⚠️ No matching options found for clarification keys")
                options = [
                    {
                        "index": idx + 1,
                        "indicator_key": c['indicator_key'],
                        "indicator_name": c['indicator_name'],
                        "program_id": c.get('program_id'),
                        "score": c.get('score', 0)
                    }
                    for idx, c in enumerate(candidates[:5])
                ]
            
            logger.info(f"❓ Requesting clarification for {len(options)} indicators")
            for opt in options:
                logger.info(f"   {opt['index']}. [{opt['indicator_key']}] {opt['indicator_name']}")
            
            logger.info(f"=" * 100)
            logger.info(f"✅ RETURNING CLARIFICATION OPTIONS: {len(options)} options")
            logger.info(f"=" * 100)
            
            return (None, options[:5])
        
        elif action == "NO_MATCH":
            logger.info("📍 Processing NO_MATCH action")
            logger.warning(f"   Reasoning: {reasoning}")
            
            # Get suggested alternatives
            suggested_keys = llm_result.get("suggested_alternatives", [])
            
            if not suggested_keys:
                logger.info("   No suggested_alternatives - using top 10 from search")
                suggested_keys = [c['indicator_key'] for c in candidates[:10]]
            
            logger.info(f"   Suggested keys: {suggested_keys[:5]}...")
            
            # Build nearest options
            nearest_options = []
            for c in candidates:
                if c['indicator_key'] in suggested_keys:
                    nearest_options.append({
                        "index": len(nearest_options) + 1,
                        "indicator_key": c['indicator_key'],
                        "indicator_name": c['indicator_name'],
                        "program_id": c.get('program_id'),
                        "score": c.get('score', 0),
                        "is_nearest": True
                    })
            
            if not nearest_options:
                logger.warning("⚠️ No matching nearest options - using top 10")
                nearest_options = [
                    {
                        "index": idx + 1,
                        "indicator_key": c['indicator_key'],
                        "indicator_name": c['indicator_name'],
                        "program_id": c.get('program_id'),
                        "score": c.get('score', 0),
                        "is_nearest": True
                    }
                    for idx, c in enumerate(candidates[:10])
                ]
            
            logger.info(f"📊 Returning {len(nearest_options)} nearest matches")
            for opt in nearest_options[:5]:
                logger.info(f"   {opt['index']}. [{opt['indicator_key']}] {opt['indicator_name']}")
            
            logger.info(f"=" * 100)
            logger.info(f"✅ RETURNING NEAREST MATCHES: {len(nearest_options)} options")
            logger.info(f"=" * 100)
            
            return (None, nearest_options)
        
        else:
            # Unknown or missing action
            logger.error(f"❌ UNEXPECTED ACTION: '{action}'")
            logger.error(f"   Full LLM result: {llm_result}")
            
            logger.info("   Falling back to nearest matches")
            
            nearest_options = [
                {
                    "index": idx + 1,
                    "indicator_key": c['indicator_key'],
                    "indicator_name": c['indicator_name'],
                    "program_id": c.get('program_id'),
                    "score": c.get('score', 0),
                    "is_nearest": True
                }
                for idx, c in enumerate(candidates[:10])
            ]
            
            logger.info(f"=" * 100)
            logger.info(f"⚠️ RETURNING FALLBACK NEAREST MATCHES: {len(nearest_options)} options")
            logger.info(f"=" * 100)
            
            return (None, nearest_options)
        
    def resolve_locations(
        self,
        location_dict: Dict[str, str]
    ) -> Dict[str, Optional[str]]:
        """Resolve location names (supports all levels: country, province, lga, ward, facility)"""
        
        # Normalize location keys first
        normalized_locations = {}
        for key, value in (location_dict or {}).items():
            k = key.lower()
            if k == "state":
                normalized_locations["province"] = value
            elif k == "district":
                normalized_locations["lga"] = value
            elif k == "ward":
                normalized_locations["ward"] = value
            elif k == "facility":
                normalized_locations["facility"] = value
            elif k == "country":
                normalized_locations["country"] = value
            else:
                normalized_locations[k] = value

        resolved = {}
        
        for level, name in normalized_locations.items():
            if not name:
                resolved[level] = None
                continue
            
            # Handle lists or single names
            name_list = name if isinstance(name, list) else [name]
            resolved[level] = []

            for single_name in name_list:
                if level == "country":
                    resolved[level].append("Nigeria")
                    continue
                
                all_locations = self.neo4j_tools.get_all_locations(level)
                
                name_lower = single_name.lower().strip()
                exact_match = None
                
                for loc in all_locations:
                    if loc.lower().strip() == name_lower:
                        exact_match = loc
                        break
                
                if exact_match:
                    resolved[level].append(exact_match)
                    logger.info(f"✅ Exact match ({level}): {single_name} -> {exact_match}")
                    continue
                
                best_match = None
                best_score = 0.0
                
                for loc in all_locations:
                    loc_lower = loc.lower().strip()
                    
                    if len(name_lower) >= 3:
                        if name_lower in loc_lower:
                            score = len(name_lower) / len(loc_lower)
                            if score > best_score:
                                best_score = score
                                best_match = loc
                        elif loc_lower in name_lower:
                            score = len(loc_lower) / len(name_lower)
                            if score > best_score and score > 0.8:
                                best_score = score
                                best_match = loc
                
                if best_match and best_score > 0.6:
                    resolved[level].append(best_match)
                    logger.info(f"✅ Fuzzy match ({level}): {single_name} -> {best_match} (score: {best_score:.2f})")
                else:
                    resolved[level].append(None)
                    logger.warning(f"❌ No match for {level}: {single_name}")
        
        return resolved
