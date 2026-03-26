import re
from typing import List, Dict, Tuple, Optional

class DocumentLine:
    def __init__(self, text: str, line_num: int):
        self.text = text
        self.clean_text = text.strip()
        self.line_num = line_num
        self.classification = "UNKNOWN"
        self.section = "UNCATEGORIZED"
        self.is_gated = False

class DocumentStructureParser:
    """
    Parses a lab report document into accurate sections and line classifications
    to prevent false positive extractions from footnotes, addresses, and guideline tables.
    """
    
    # 1. Section Headers (Case Insensitive)
    SECTION_KEYWORDS = {
        "panel", "screen", "profile", "examination", 
        "hemogram", "cbc", "differential", "indices", 
        "liver", "kidney", "renal", "thyroid", "lipid", 
        "metabolic", "electrolytes", "vitamin", "hormones",
        "parameters", "investigation", "table"
    }

    # 2. Blocklisted Sections (We never extract from these)
    IGNORE_SECTIONS = {
        "interpretation", "reference", "guidelines", "notes", 
        "comments", "method", "methodology", "end of report", 
        "disclaimer", "accreditation"
    }

    # 3. Explicit Noise Patterns (Regex)
    NOISE_PATTERNS = [
        r"page\s*\d+",                   # Page numbers
        r"risk\s*category",              # Risk tables
        r"low\s*risk|high\s*risk",       # Guideline text
        r"extreme|moderate|borderline",  # Risk levels
        r"telephone|tel|fax|email",      # Contact info
        r"sector|road|lane|st\.",        # Addresses
        r"dr\.|doctor|m\.b\.b\.s",       # Doctor names (metadata)
        r"sample\s*collected",           # Metadata
        r"authorized\s*signatory",       # Signature
        r"laboratory",                   # Header/Footer
        r"generated\s*on",               # Timestamps
        r"sex|age|gender|pid",           # Patient metadata
        # User defined strict metadata blocklist
        r"wm17spf|lab\s*no|block|delhi|iso|cap|accredited|certified|reported|collected",
        # Additional patterns for your specific lab report
        r"dummy\s*lab",                  # Lab name headers
        r"by\s*self",                    # Collection method
        r"interval\s*\w+",               # Interval headers
        r"calculated\s*\w+",             # Calculated fields
        r"note\s*\d+",                   # Notes
        r"analytical\s*variations",      # Method notes
        r"three\s*serial\s*samples",     # Method descriptions
        r"per\s*lipid\s*association",   # Guidelines
        r"non-pharmacological\s*intervention", # Instructions
        r"seasonal\s*variation",         # Explanatory text
        r"potential\s*risk\s*group",     # Risk categories
        r"optional\s*goal",              # Guidelines
        r"diagnosing\s*therapeutic\s*goals", # Guidelines
        r"hba1c\s*in\s*%",              # Reference tables
        r"kindly\s*submit\s*request",    # Instructions
        r"possible\s*remedial\s*action", # Instructions
        r"volume\s*of\s*blood",          # Explanatory text
        r"impedence\s*\w+",              # Method descriptions
        r"photometry|calculated|impedence", # Methods
        r"hplc|ngsp|certified",         # Method certifications
        r"estimated\s*average\s*glucose", # Calculated values
        r"risk\s*group",                 # Risk categories
        r"cholecalciferol\s*metabolites", # Explanatory text
        r"calcium\s*absorption",         # Explanatory text
        r"oh\s*levels\s*exceeding",      # Explanatory text
        r"variation\s*reaching\s*peak",  # Explanatory text
        r"minimum\s*between",            # Explanatory text
        r"order\s*of\s*\d+%",            # Explanatory text
        r"measured\s*serum\s*tsh",       # Explanatory text
        r"steroid\s*therapy",            # Explanatory text
        r"total\s*t4/t3\s*concentration", # Explanatory text
        r"some\s*individuals",           # Explanatory text
        r"differential\s*page",          # Footer text
        r"complete\s*blood\s*count",     # Panel headers (extract tests individually)
    ]

    def __init__(self):
        pass

    def parse(self, full_text: str) -> List[DocumentLine]:
        lines = full_text.split('\n')
        doc_lines = [DocumentLine(line, i) for i, line in enumerate(lines)]
        
        current_section = "HEADER_METADATA"
        
        for doc_line in doc_lines:
            text_lower = doc_line.clean_text.lower()
            
            # --- Step 1: Blank Line Check ---
            if not doc_line.clean_text:
                doc_line.classification = "EMPTY"
                doc_line.is_gated = True
                continue

            # --- Step 2: Noise / Metadata Detection ---
            is_noise = False
            for pattern in self.NOISE_PATTERNS:
                if re.search(pattern, text_lower):
                    doc_line.classification = "METADATA_OR_NOISE"
                    doc_line.is_gated = True # GATED: Do not extract
                    is_noise = True
                    break
            if is_noise:
                continue

            # --- Step 3: Section Header Detection ---
            # Heuristic: Short line, uppercase or distinct, contains keywords
            # Check for words like "LIDIP PROFILE", "LIVER FUNCTION TEST"
            # Avoiding false positives like "Test result is high"
            if len(text_lower) < 60 and any(k in text_lower for k in self.SECTION_KEYWORDS):
                # Ensure it's not a narrative sentence
                if not re.search(r"is|are|was|were", text_lower): 
                    # Check against "Interpretation Table" type headers
                    if any(bad in text_lower for bad in self.IGNORE_SECTIONS):
                        current_section = "IGNORED_SECTION"
                        doc_line.classification = "SECTION_HEADER_IGNORED"
                    else:
                        current_section = text_lower.upper() # Start new valid section
                        doc_line.classification = "SECTION_HEADER_VALID"
                    
                    doc_line.is_gated = True # Don't extract from the header itself
                    continue

            # --- Step 4: Table / Interpretation Gating ---
            # If we are in an ignored section (like "Notes"), gate everything
            if current_section == "IGNORED_SECTION":
                doc_line.classification = "IGNORED_CONTENT"
                doc_line.is_gated = True
                continue
            
            # Check for row-like structure (guideline tables often have 3+ numbers or ranges without a clear test name)
            # Or text that says "Adults: < 200"
            if re.search(r":\s*[<>]?=?\s*\d", text_lower) and ("ref" in text_lower or "limit" in text_lower):
                 doc_line.classification = "REFERENCE_RANGE_TEXT"
                 doc_line.is_gated = True
                 continue

            # --- Step 5: Test Candidate Validation ---
            # A valid test line usually has: Name ... Value ... [Unit]
            # It should NOT be just text.
            # It SHOULD have a number.
            has_number = bool(re.search(r"\d", text_lower))
            if has_number:
                doc_line.classification = "TEST_CANDIDATE"
                doc_line.section = current_section
                doc_line.is_gated = False # PERMITTED for extraction
            else:
                doc_line.classification = "NARRATIVE_TEXT"
                doc_line.is_gated = True # No number, no test result

        return doc_lines

