import re
from logic.clinical_engine import ClinicalEngine
from logic.document_structure import DocumentStructureParser

def is_valid_lab_test(test_name, value, unit):
    """
    Additional validation to ensure we only extract actual lab test parameters
    """
    # CRITICAL: Reject "Not found" units immediately
    if not unit or unit.strip() == "Not found" or unit.strip() == "Unknown":
        return False
    
    # Must have a medical unit
    medical_units = ['mg/dL', 'U/L', 'g/dL', 'mEq/L', '%', 'pg/mL', 'ng/mL', 'nmol/L', 'IU/mL', 'thou/mm3', 'mill/mm3']
    if not any(med_unit in unit for med_unit in medical_units):
        return False
    
    # Test name should contain medical terms AND be reasonable length
    medical_keywords = [
        'serum', 'blood', 'hemoglobin', 'creatinine', 'urea', 'uric', 'ast', 'sgot', 'alt', 'sgpt',
        'ggtp', 'alkaline', 'phosphatase', 'bilirubin', 'protein', 'albumin', 'globulin', 'calcium',
        'phosphorus', 'sodium', 'potassium', 'chloride', 'cholesterol', 'triglycerides', 'hdl', 'ldl',
        'vldl', 'glucose', 'vitamin', 'b12', 'cyanocobalamin', 'hydroxy', 't3', 't4', 'tsh',
        'hba1c', 'rbc', 'wbc', 'platelet', 'pcv', 'mcv', 'mch', 'mchc', 'rdw', 'leukocyte',
        'neutrophils', 'lymphocytes', 'monocytes', 'eosinophils', 'basophils'
    ]
    
    test_name_lower = test_name.lower()
    
    # Reject obvious non-test patterns
    reject_patterns = [
        'by self', 'gender', 'collected', 'interval', 'calculated', 'note', 'analytical',
        'risk group', 'extreme', 'very', 'high', 'moderate', 'low', 'deficient', 'potential',
        'calcium absorption', 'cholecalciferol metabolites', 'oh levels', 'seasonal variation',
        'variation reaching', 'minimum between', 'order of', 'measured serum', 'steroid therapy',
        'total t4/t3 concentration', 'some individuals', 'differential page', 'volume of blood',
        'kindly submit', 'possible remedial action', 'tel', 'fax', 'lab delhi', 'cap', 'accredited',
        'iso', 'certified', 'estimated average glucose', 'risk diagnosing', 'therapeutic goals',
        'hba1c in %', 'wm17spf', 'page', 'block e', 'sector', 'delhi', 'rohini', 'new delhi'
    ]
    
    # Reject if contains any reject pattern
    for pattern in reject_patterns:
        if pattern in test_name_lower:
            return False
    
    # Must contain at least one medical keyword
    if not any(keyword in test_name_lower for keyword in medical_keywords):
        return False
    
    # Test name should be reasonable length (not too short, not too long)
    if len(test_name.strip()) < 3 or len(test_name.strip()) > 100:
        return False
    
    # Value should be in a reasonable range for lab tests
    try:
        val = float(value)
        if val < 0 or val > 10000:  # Most lab values are in this range
            return False
    except ValueError:
        return False
    
    return True

# Initialize Engines
engine = ClinicalEngine()
parser = DocumentStructureParser()

def analyze_report(text, user_id=None):
    """
    Robust Two-Stage Analysis Pipeline:
    Stage 1: Structural Parsing & Gating (Block guidelines, headers, metadata)
    Stage 2: Clinical NER (Strict extraction on valid lines only)
    Stage 3: Clinical Evaluation (Engine)
    """
    
    # --- STAGE 1: Structure & Gating ---
    doc_lines = parser.parse(text)
    
    extracted = []
    
    # Track items dropped due to CLINICAL INVALIDITY (Stage 3 failures)
    # We do NOT count metadata drops (Stage 1/2) as "Unknowns" because they aren't clinical data.
    unknown_count = 0
    
    # Regex for Test Extraction: "Test Name  Value  Unit"
    # More strict: Must have proper medical unit, avoid "Not found"
    extraction_pattern = re.compile(
        r"^(?P<name>[A-Za-z0-9\s\(\)\-\,\.\:]+?)"       # Test Name (greedy but stopped by nums)
        r"\s+"                                          # Required whitespace
        r"(?P<value>\d+(?:\.\d+)?)"                    # Value (Integer or Float)
        r"\s+"                                          # Required whitespace  
        r"(?P<unit>[a-zA-Z/%^]+(?:\/[a-zA-Z]+)?)"       # Unit (Required, no "Not found")
    )

    for line_obj in doc_lines:
        if line_obj.is_gated:
            continue
            
        # --- STAGE 2: Extraction ---
        match = extraction_pattern.search(line_obj.clean_text)
        if match:
            raw_name = match.group("name").strip()
            value_str = match.group("value")
            unit = match.group("unit")
            
            # Cleanup Name
            if not raw_name or len(raw_name) < 2: continue
            
            # FILTER 1: Kill metadata at source (Checking against a hardcoded list of offenders first)
            # Just in case regex pattern in document_structure didn't catch it
            DENY_LIST = ["page", "wm17spf", "lab no", "block", "sector", "delhi", 
                        "fax", "tel", "iso", "cap", "accredited", "certified", 
                        "reported", "collected", "age", "gender", "dummy lab", "by self",
                        "interval", "calculated", "note", "analytical variations",
                        "three serial samples", "per lipid association", "non-pharmacological",
                        "seasonal variation", "potential risk group", "optional goal",
                        "diagnosing therapeutic goals", "hba1c in %", "kindly submit request",
                        "possible remedial action", "volume of blood", "impedence",
                        "photometry", "hplc", "ngsp", "estimated average glucose",
                        "risk group", "cholecalciferol metabolites", "calcium absorption",
                        "oh levels exceeding", "variation reaching peak", "minimum between",
                        "order of", "measured serum tsh", "steroid therapy",
                        "total t4/t3 concentration", "some individuals", "differential page",
                        "complete blood count", "laboratory", "rohini", "new delhi"]
            
            if any(bad in raw_name.lower() for bad in DENY_LIST): 
                 continue

            unit = unit.strip() if unit else "Unknown"
            
            # FILTER 3: Value existence gate
            # Regex enforces digit, but we double ensure it's not None or "Not found"
            if not value_str or value_str.lower() in ["not found", "null", "none"]:
                continue
                
            try:
                value = float(value_str)
            except ValueError:
                continue 

            # FILTER 4: Additional medical validation
            if not is_valid_lab_test(raw_name, value, unit):
                continue

            # FILTER 5: Guideline-table suppression
            # We check the line classification from Stage 1
            if line_obj.classification == "REFERENCE_RANGE_TEXT" or line_obj.section in parser.IGNORE_SECTIONS:
                # Treat as pure reference, do NOT extract as result
                continue

            # --- STAGE 3: Clinical Evaluation ---
            finding = engine.evaluate(raw_name, value, unit)
            
            # RULE 2 & 4 (Check status from engine evaluation)
            # If engine returns "Unknown", it failed whitelisting or unit sanity.
            if finding["status"] == "Unknown":
                 # This was a candidate line (passed regex) but failed strict clinical validation.
                 # We track it to warn the user that something was suppressed.
                 unknown_count += 1
                 continue
            
            extracted.append({
                "test_name": finding.get("standard_name", raw_name),
                "standard_name": finding.get("standard_name", raw_name),
                "explanation": finding.get("explanation", ""),
                "value": value,
                "unit": unit,
                "status": finding["status"],
                "loinc": finding["loinc"],
                "snomed": finding["snomed"],
                "score": finding.get("score", 0),
                "impact": finding.get("impact", "General wellness"),
                "system": finding.get("system"),
                "section": line_obj.section # Pass section info for grouping later if needed
            })

    # Deduplication (Keep first occurrence of a standardized name)
    unique_extracted = []
    seen = set()
    for item in extracted:
        key = item["test_name"].lower()
        if key not in seen:
            unique_extracted.append(item)
            seen.add(key)
    
    # Narrative Generation
    patient_explanation = engine.generate_patient_narrative(unique_extracted, unknown_count)
    doctor_summary = engine.generate_doctor_summary(unique_extracted, unknown_count)

    return {
        "entities": unique_extracted,
        "patient_explanation": patient_explanation,
        "doctor_summary": doctor_summary
    }

# Alias for backward compatibility
def analyze_report_with_openai(text, api_key=None):
    return analyze_report(text)
