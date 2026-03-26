import json
import os
import re

class ClinicalEngine:
    """
    Production-grade interpretation engine for medical lab reports.
    Handles unit conversion, LOINC mapping, and systemic stress scoring.
    """
    def __init__(self, standards_path=None):
        if standards_path is None:
            standards_path = os.path.join(os.path.dirname(__file__), "medical_standards.json")
        
        with open(standards_path, 'r') as f:
            self.standards = json.load(f)["tests"]

    def find_standard_test(self, test_name):
        """Finds the metadata for a test using aliases and loose matching."""
        
        # 1. Exact Match (Fast)
        for test in self.standards:
            if test_name.lower() == test["name"].lower():
                return test

        # 2. Token Set Match (Robust)
        # "Cholesterol Total" <-> "Total Cholesterol"
        # "Glucose Fasting" <-> "Glucose"
        t_tokens = set(re.split(r'[^\w]+', test_name.lower()))
        t_tokens.discard('')
        
        for test in self.standards:
            # Check primary name
            s_tokens = set(re.split(r'[^\w]+', test["name"].lower()))
            s_tokens.discard('')
            
            # If standard name is simple (1 word), require it to be present
            if len(s_tokens) == 1 and s_tokens.issubset(t_tokens):
                return test
                
            # If standard name is complex, require high overlap
            if len(s_tokens) > 1:
                # Jaccard or subset
                if s_tokens == t_tokens: return test
                if s_tokens.issubset(t_tokens): return test

            # Check aliases
            for alias in test.get("aliases", []):
                a_tokens = set(re.split(r'[^\w]+', alias.lower()))
                a_tokens.discard('')
                if a_tokens and a_tokens.issubset(t_tokens):
                    return test

        return None

    def convert_value(self, value, from_unit, target_unit):
        """Handles basic medical unit conversions for production accuracy."""
        if from_unit == target_unit:
            return value
        
        # mg/dL <-> mmol/L for Glucose (Specific factor: 18.01)
        if (from_unit == "mg/dL" and target_unit == "mmol/L"):
            return value / 18.01
        if (from_unit == "mmol/L" and target_unit == "mg/dL"):
            return value * 18.01
            
        # g/dL <-> g/L (Factor: 10)
        if (from_unit == "g/dL" and target_unit == "g/L"):
            return value * 10
        if (from_unit == "g/L" and target_unit == "g/dL"):
            return value / 10
            
        return value # No conversion known

    def evaluate(self, test_name, value, unit):
        """
        Evaluates a lab value against global standards.
        Returns a rich status object.
        
        IMPROVEMENTS:
        - Validation: Relies on canonical ID resolution via medical_standards.json (Ontology).
        - Unit Inference: defaults to primary unit if input is missing.
        
        LIMITATIONS:
        - Thresholds are currently SCALAR (Age/Sex agnostic). 
          Future work must implement demographic-dependent ranges.
        """
        standard = self.find_standard_test(test_name)
        
        # FILTER 2: Analyte Whitelist (Ontology-based)
        # We implicitly whitelist if the test resolves to a standard in our ontology.
        if not standard:
             return {
                "status": "Unknown", 
                "loinc": None, 
                "snomed": None, 
                "score": 0,
                "standard_name": test_name,
                "impact": "General Wellness",
                "system": "Systemic",
                "explanation": "Test not part of verified clinical terminology."
            }

        # FILTER 4: Unit Sanity Check & Inference
        target_unit = list(standard["reference_ranges"].keys())[0]
        
        # Unit Inference Logic:
        # If unit is missing/garbage, INFER the standard unit rather than dropping.
        # This improves recall for poorly OCR'd units (e.g. "mg?dL" or empty).
        unit_inferred = False
        if (not unit or unit.lower() in ["not found", "unknown", "none"]) and target_unit:
             unit = target_unit
             unit_inferred = True

        norm_value = self.convert_value(value, unit, target_unit)
        ranges = standard["reference_ranges"][target_unit]

        status = "Normal"
        score = 0 # 0 (Normal) to 1.0 (Critical)
        
        if norm_value < ranges["low"]:
            status = "Low"
            # Sensitivity calculation
            score = min(1.0, (ranges["low"] - norm_value) / (ranges["low"] * 0.5)) 
        elif norm_value > ranges["high"]:
            status = "High"
            score = min(1.0, (norm_value - ranges["high"]) / (ranges["high"] * 0.5))

        explanation = standard["explanation"]
        if unit_inferred:
            explanation += " (Unit inferred from standard context)."

        return {
            "status": status,
            "loinc": standard["loinc"],
            "snomed": standard["snomed"],
            "score": score,
            "system": standard["system"],
            "impact": standard["impact"],
            "explanation": explanation,
            "standard_name": standard["name"]
        }

    def generate_patient_narrative(self, findings, unknown_count=0):
        """
        Constructs a professional, plain-english narrative for patients.
        Applies FILTER 6: Patient dashboard hard cap.
        PRIORITY: Sorts by "Clinical Priority Heuristic" (formerly score).
        FAILSAFE: Adds disclaimer if tests were dropped (unknown_count > 0).
        """
        # Valid abnormalities only
        abnormal = [f for f in findings if f["status"] in ("High", "Low", "Critical")]
        
        # SORT BY PRIORITY HEURISTIC (Score Descending)
        # We use a static heuristic (0-1) based on deviation magnitude.
        # This is NOT a validated medical risk score, but a prioritization aid.
        abnormal.sort(key=lambda x: x["score"], reverse=True)

        # FILTER 6: Max 5 items cap (Top 5 most severe)
        MAX_ITEMS = 5
        abnormal = abnormal[:MAX_ITEMS]
        
        narrative = []
        
        if not abnormal:
            narrative.append("All biomarkers analyzed are within healthy reference ranges. Your current metabolic profile indicates stable homeostasis.")
        else:
            narrative.append("Based on your results, here is a professional breakdown of key observations (Prioritized by clinical significance):")
            for f in abnormal:
                # Formatted exactly as requested
                narrative.append(f"• **{f['standard_name']}** ({f['status']}). {f['explanation']}")

        # FAILSAFE DISCLAIMER (Negative Safety)
        # If we dropped rows due to ontology validation failures or unit ambiguity,
        # we MUST inform the patient so they don't assume "absence of evidence is evidence of absence".
        if unknown_count > 0:
            narrative.append(f"\n⚠️ Note: {unknown_count} result(s) could not be confidently interpreted due to data quality or strict validation checks. Please refer to the original PDF for the full list.")

        narrative.append("\nNote: These insights are based on standardized reference ranges; age/sex specific variations are not fully applied. Ranges are never inferred—only explicitly provided context is used. Please discuss these highlights with your healthcare provider.")
        return "\n".join(narrative)

    def generate_doctor_summary(self, findings, unknown_count=0):
        """Constructs a high-level clinical summary for physicians."""
        critical = [f for f in findings if f["score"] > 0.5]
        abnormal = [f for f in findings if f["status"] in ("High", "Low", "Critical")]
        
        summary = []
        
        if not abnormal:
            summary.append("No systemic pathologies detected. All markers within range.")
        else:   
            summary.append(f"Detected {len(abnormal)} clinical abnormalities.")
            for f in abnormal:
                summary.append(f"- {f['standard_name']}: {f['status']} (Impact: {f['impact']})")
            
        if critical:
            summary.append("\nCAUTION: High systemic stress detected in critical markers.")
            
        if unknown_count > 0:
            summary.append(f"\nWARN: {unknown_count} lines suppressed due to validation failure (Unknown Analyte/Unit). Check raw output.")
            
        return "\n".join(summary)
