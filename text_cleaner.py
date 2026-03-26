import re

"""
WARNING: Heuristic normalization only. 
DO NOT USE for unverified clinical entry.
This module performs aggressive string manipulation that may alter clinical meaning.
Use only for search indexing or preliminary analysis.
"""

def clean_text(text):
    """
    Cleans and standardizes extracted text.
    - Removes extra whitespace
    - Normalizes units and common OCR typos
    - Removes common OCR noise (isolated special chars)
    """
    if not text:
        return ""

    # Common OCR Typos
    replacements = {
        "mgidL": "mg/dL",
        "mg/dl": "mg/dL",
        "g/dL": "g/dL",
        "mg/d1": "mg/dL",
        "m9/dL": "mg/dL",
        "mg/L": "mg/L", 
    }
    
    for bad, good in replacements.items():
        text = text.replace(bad, good)
        
    # Remove lines that are just random special characters or very short noise
    # e.g., "..." or ";;;" or single letters like "e" on a line standalone?
    # Be careful not to remove valid short codes, but pure symbols can go.
    text = re.sub(r'(?m)^[\W_]+$', '', text)
    
    # Remove isolated single characters that are likely noise (except meaningful ones like 'H', 'L' in labs)
    # This regex removes single chars surrounded by spaces, unless they are specific.
    # Actually, simplistic removal might be dangerous for "Vitamin D".
    # Let's stick to cleaning non-alphanumeric noise.
    
    # Normalize whitespace
    text = re.sub(r'\s+', ' ', text).strip()
    
    return text

def normalize_test_name(test_name):
    """
    Matches test names to a standard list (placeholder for LOINC mapping).
    """
    test_name = test_name.lower().strip()
    mapping = {
        "glucose fasting": "Glucose [Mass/volume] in Serum or Plasma --Fasting",
        "hba1c": "Hemoglobin A1c/Hemoglobin.total in Blood",
        # Add more mappings here
    }
    return mapping.get(test_name, test_name)
