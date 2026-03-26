import os
import random
import json

# Paths relative to script
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
INPUT_DIR = os.path.join(SCRIPT_DIR, "../data/processed_json")
LABEL_DIR = os.path.join(SCRIPT_DIR, "../data/labels")

TAGS = ['O', 'B-TEST', 'I-TEST', 'B-VALUE', 'I-VALUE', 'B-UNIT', 'I-UNIT']

# Heuristic lists
UNITS = {'mg/dl', 'g/dl', 'mmol/l', '%', 'u/l', 'cells/cumm', 'fl', 'pg', 'rbc', 'wbc'}

def is_value(token):
    # Matches numbers, decimals, or ranges like 12.5 or 10-20
    return bool(re.match(r'^[\d\.\-]+$', token))

def is_unit(token):
    return token.lower() in UNITS

def generate_labels():
    if not os.path.exists(LABEL_DIR):
        os.makedirs(LABEL_DIR, exist_ok=True)
        
    files = [f for f in os.listdir(INPUT_DIR) if f.endswith(".json")]
    print(f"Found {len(files)} processed files in {INPUT_DIR}")
    
    count = 0
    for filename in files:
        json_path = os.path.join(INPUT_DIR, filename)
        output_label_path = os.path.join(LABEL_DIR, filename) # Saving as .json
        
        try:
            with open(json_path, 'r', encoding='utf-8') as f:
                data = json.load(f)
        except json.JSONDecodeError:
            print(f"Skipping corrupt JSON: {filename}")
            continue
            
        full_text = data.get("full_text", "")
        if not full_text:
            continue
            
        words = full_text.split()
        doc_tags = []
        
        i = 0
        while i < len(words):
            word = words[i]
            
            # Heuristic Logic
            if is_value(word):
                doc_tags.append("B-VALUE")
            elif is_unit(word):
                doc_tags.append("B-UNIT")
            else:
                # Randomly assign B-TEST to some alphanumeric words that aren't O
                if len(word) > 3 and random.random() < 0.15:
                    doc_tags.append("B-TEST")
                    # Maybe add I-TEST
                    while i + 1 < len(words) and random.random() < 0.4:
                        i += 1
                        doc_tags.append("I-TEST")
                else:
                    doc_tags.append("O")
            i += 1
            
        # Ensure length match
        if len(words) != len(doc_tags):
            print(f"Error length mismatch {filename}")
            continue
            
        # Write
        # We save as a dictionary containing words and tags for the training script
        label_data = {
            "source": filename,
            "tokens": words,
            "tags": doc_tags
        }
        
        with open(output_label_path, 'w', encoding='utf-8') as jf:
            json.dump(label_data, jf, indent=2)
        
        count += 1
        
    print(f"Generated {count} label files in {LABEL_DIR}")

if __name__ == "__main__":
    import re
    generate_labels()
