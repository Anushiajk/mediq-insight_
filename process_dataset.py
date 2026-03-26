import os
import glob
import json
import re
import argparse
from datetime import datetime
from concurrent.futures import ProcessPoolExecutor, as_completed
# ocr_engine refactored to use hybrid pipeline
from preprocessing.ocr_engine import extract_text_and_layout
from preprocessing.text_cleaner import clean_text

# Configuration Defaults (can be overridden by args)
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DATASET_DIR = os.path.join(SCRIPT_DIR, "../dataset")
OUTPUT_DIR = os.path.join(SCRIPT_DIR, "../data/processed_json")
# Include PDFs
EXTENSIONS = ['*.png', '*.jpg', '*.jpeg', '*.pdf']

def validate_extraction(record, min_tokens=5):
    """
    Validate the extracted record.
    Returns (is_valid, reason)
    """
    full_text = record.get("full_text", "")
    if not full_text:
        return False, "Empty text"
    
    # Check for non-whitespace content (simple token count)
    tokens = full_text.split()
    if len(tokens) < min_tokens:
        return False, f"Too few tokens ({len(tokens)} < {min_tokens})"
        
    return True, "OK"

def process_file(file_path):
    """
    Process a single file (Image or PDF) -> JSON
    Executed in parallel process.
    """
    try:
        filename = os.path.basename(file_path)
        base_name, _ = os.path.splitext(filename)
        output_path = os.path.join(OUTPUT_DIR, base_name + ".json")

        # Skip if already exists
        if os.path.exists(output_path):
            return f"Skipped {filename} (Exists)", None

        # 1. OCR Extraction (Hybrid)
        blocks = extract_text_and_layout(file_path)
        
        # 2. Construct Record
        full_text = " ".join([b['text'] for b in blocks])
        full_text_cleaned = clean_text(full_text)
        
        # Calculate stats
        confidences = [b['confidence'] for b in blocks if 'confidence' in b]
        avg_conf = sum(confidences) / len(confidences) if confidences else 0.0
        
        record = {
            "metadata": {
                "source_image": filename,
                "ocr_model": "hybrid_tess_easy",
                "processed_at": datetime.utcnow().isoformat() + "Z",
                "avg_confidence": avg_conf,
                "block_count": len(blocks)
            },
            "full_text": full_text_cleaned,
            "blocks": blocks
        }
        
        # 3. Validation
        is_valid, reason = validate_extraction(record)
        if not is_valid:
             # Option: Save to a "failed" folder or just log and skip?
             # User requested "Discard empty files".
             return f"Discarded {filename}: {reason}", None

        # 4. Save
        with open(output_path, 'w', encoding='utf-8') as f:
            json.dump(record, f, indent=2)
            
        return f"Processed {filename}", {
            "tokens": len(full_text_cleaned.split()),
            "confidence": avg_conf
        }
        
    except Exception as e:
        return f"Failed {os.path.basename(file_path)}: {str(e)}", None

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--workers", type=int, default=os.cpu_count(), help="Number of parallel workers")
    args = parser.parse_args()

    if not os.path.exists(OUTPUT_DIR):
        os.makedirs(OUTPUT_DIR, exist_ok=True)
        print(f"Created output directory: {OUTPUT_DIR}")

    files = []
    for ext in EXTENSIONS:
        # Recursive glob might be better if user has folders
        files.extend(glob.glob(os.path.join(DATASET_DIR, "**", ext), recursive=True))
    
    files = list(set(files))
    total_files = len(files)
    print(f"Found {total_files} files. Starting processing with {args.workers} workers...")
    
    stats = {
        "processed": 0,
        "skipped": 0,
        "discarded": 0,
        "failed": 0,
        "total_tokens": 0,
        "avg_confidence_accum": 0.0
    }
    
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        # Submit all jobs
        future_to_file = {executor.submit(process_file, f): f for f in files}
        
        for future in as_completed(future_to_file):
            msg, data = future.result()
            print(msg)
            
            if msg.startswith("Processed"):
                stats["processed"] += 1
                if data:
                    stats["total_tokens"] += data["tokens"]
                    stats["avg_confidence_accum"] += data["confidence"]
            elif msg.startswith("Skipped"):
                stats["skipped"] += 1
            elif msg.startswith("Discarded"):
                stats["discarded"] += 1
            else:
                stats["failed"] += 1

    # Final Report
    processed_count = stats["processed"]
    avg_conf = stats["avg_confidence_accum"] / processed_count if processed_count > 0 else 0
    avg_tokens = stats["total_tokens"] / processed_count if processed_count > 0 else 0
    
    print("\n" + "="*40)
    print("Processing Complete")
    print(f"Total Files: {total_files}")
    print(f"Processed:   {processed_count}")
    print(f"Skipped:     {stats['skipped']}")
    print(f"Discarded:   {stats['discarded']}")
    print(f"Failed:      {stats['failed']}")
    print("-" * 20)
    print(f"Avg Tokens/File: {avg_tokens:.2f}")
    print(f"Avg Confidence:  {avg_conf:.4f}")
    print("="*40)

if __name__ == "__main__":
    main()
