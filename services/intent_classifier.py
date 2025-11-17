from typing import Dict, Any, List, Optional
import re
from difflib import SequenceMatcher


class IntentClassifier:
    
    ORDINAL_MAP = {
        "first": 1, "1st": 1,
        "second": 2, "2nd": 2,
        "third": 3, "3rd": 3,
        "fourth": 4, "4th": 4,
        "fifth": 5, "5th": 5,
        "sixth": 6, "6th": 6,
        "seventh": 7, "7th": 7,
        "eighth": 8, "8th": 8,
        "ninth": 9, "9th": 9,
        "tenth": 10, "10th": 10,
        "eleventh": 11, "11th": 11,
        "twelfth": 12, "12th": 12,
        "thirteenth": 13, "13th": 13,
        "fourteenth": 14, "14th": 14,
        "fifteenth": 15, "15th": 15,
        "sixteenth": 16, "16th": 16,
        "seventeenth": 17, "17th": 17,
        "eighteenth": 18, "18th": 18,
        "nineteenth": 19, "19th": 19,
        "twentieth": 20, "20th": 20
    }
    
    GREETINGS = [
        "hello", "hi", "hey", "good morning", "good afternoon",
        "good evening", "greetings", "howdy"
    ]
    
    AFFIRMATIVE = ["yes", "yeah", "yep", "sure", "ok", "okay", "correct", "right", "exactly"]
    NEGATIVE = ["no", "nope", "nah", "wrong", "incorrect"]
    
    @staticmethod
    def is_greeting(message: str) -> bool:
        """Check if message is a greeting"""
        lower_msg = message.lower().strip()
        return any(greet in lower_msg for greet in IntentClassifier.GREETINGS)
    
    @staticmethod
    def extract_clarification_choice(message: str) -> Optional[int]:
        """Extract numeric choice from clarification response"""
        lower_msg = message.lower().strip()
        
        # Check ordinals
        for ordinal, num in IntentClassifier.ORDINAL_MAP.items():
            if ordinal in lower_msg:
                return num
        
        # Check direct numbers
        numbers = re.findall(r'\b\d+\b', message)
        if numbers:
            try:
                choice = int(numbers[0])
                if 1 <= choice <= 5:
                    return choice
            except ValueError:
                pass
        
        return None
    
    @staticmethod
    def is_affirmative(message: str) -> bool:
        """Check if message is affirmative"""
        lower_msg = message.lower().strip()
        return any(word in lower_msg for word in IntentClassifier.AFFIRMATIVE)
    
    @staticmethod
    def is_negative(message: str) -> bool:
        """Check if message is negative"""
        lower_msg = message.lower().strip()
        return any(word in lower_msg for word in IntentClassifier.NEGATIVE)
    
    @staticmethod
    def similarity_score(str1: str, str2: str) -> float:
        """Calculate similarity between two strings"""
        return SequenceMatcher(None, str1.lower(), str2.lower()).ratio()
    
    @staticmethod
    def extract_year(message: str) -> Optional[int]:
        """Extract year from message"""
        # Look for 4-digit years between 2000-2030
        years = re.findall(r'\b(20[0-3]\d)\b', message)
        if years:
            return int(years[0])
        return None
    
    @staticmethod
    def extract_month(message: str) -> Optional[int]:
        """Extract month from message"""
        month_map = {
            "january": 1, "jan": 1,
            "february": 2, "feb": 2,
            "march": 3, "mar": 3,
            "april": 4, "apr": 4,
            "may": 5,
            "june": 6, "jun": 6,
            "july": 7, "jul": 7,
            "august": 8, "aug": 8,
            "september": 9, "sep": 9, "sept": 9,
            "october": 10, "oct": 10,
            "november": 11, "nov": 11,
            "december": 12, "dec": 12
        }
        
        lower_msg = message.lower()
        for month_name, month_num in month_map.items():
            if month_name in lower_msg:
                return month_num
        
        # Check for numeric month
        month_match = re.search(r'\b(1[0-2]|0?[1-9])\b', message)
        if month_match:
            return int(month_match.group(1))
        
        return None
    
    @staticmethod
    def contains_reference_words(message: str) -> bool:
        """Check if message contains reference words like 'same', 'that', 'it'"""
        reference_words = ["same", "that", "it", "this", "these", "those", "there"]
        lower_msg = message.lower()
        return any(word in lower_msg for word in reference_words)