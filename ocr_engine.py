import easyocr
import pytesseract
import warnings
import numpy as np
import cv2
import os
from preprocessing import image_processor
from preprocessing import pdf_handler

# Suppress warnings
warnings.filterwarnings("ignore")

# Initialize readers lazily to save CPU/Memory during bulk runs
_easyocr_reader = None

def get_easyocr_reader():
    global _easyocr_reader
    if _easyocr_reader is None:
        # GPU=True if available.
        # Force CPU if desired, but Reader handles it.
        _easyocr_reader = easyocr.Reader(['en'], gpu=torch.cuda.is_available())
    return _easyocr_reader

import torch # Needed for cuda check
# Tesseract executable path for Windows
pytesseract.pytesseract.tesseract_cmd = r'C:\Program Files\Tesseract-OCR\tesseract.exe'
# Tesseract config
# PSM 6: Assume a single uniform block of text. Good for lab reports? 
# Maybe PSM 3 (Auto) or 11 (Sparse text) is better for messy tables.
# Let's try PSM 11 + whitelist for numbers/units slightly? 
# For now, default PSM 3 is usually safest, or 6.
def get_tesseract_config():
    return r'--oem 3 --psm 6'

def calculate_iou(box1, box2):
    """
    Calculate Intersection over Union (IoU) of two bounding boxes.
    Boxes are [[x1,y1], [x2,y2], [x3,y3], [x4,y4]] (EasyOCR format)
    or [x, y, w, h] (Tesseract format converted).
    Let's standardize to [x_min, y_min, x_max, y_max] for calculation.
    """
    def get_coords(box):
        # Handle EasyOCR list of lists
        xs = [p[0] for p in box]
        ys = [p[1] for p in box]
        return min(xs), min(ys), max(xs), max(ys)

    x1_min, y1_min, x1_max, y1_max = get_coords(box1)
    x2_min, y2_min, x2_max, y2_max = get_coords(box2)
    
    xi_min = max(x1_min, x2_min)
    yi_min = max(y1_min, y2_min)
    xi_max = min(x1_max, x2_max)
    yi_max = min(y1_max, y2_max)
    
    inter_width = max(0, xi_max - xi_min)
    inter_height = max(0, yi_max - yi_min)
    
    intersection = inter_width * inter_height
    
    area1 = (x1_max - x1_min) * (y1_max - y1_min)
    area2 = (x2_max - x2_min) * (y2_max - y2_min)
    
    union = area1 + area2 - intersection
    
    if union == 0:
        return 0
    return intersection / union

def merge_ocr_results(results_list, iou_threshold=0.5):
    """
    Merge results from multiple OCR passes.
    Strategies:
    1. If IoU > threshold: Keep result with higher confidence (or longer text length as tie breaker).
    2. If IoU < threshold: Keep both (distinct words).
    
    results_list: list of lists of blocks.
    """
    # Flatten all results into a single list
    all_blocks = []
    for res in results_list:
        all_blocks.extend(res)
        
    # Sort by confidence descending
    all_blocks.sort(key=lambda x: x['confidence'], reverse=True)
    
    merged_blocks = []
    
    while all_blocks:
        best_block = all_blocks.pop(0)
        
        # Check against already accepted blocks
        is_duplicate = False
        for kept in merged_blocks:
            if calculate_iou(best_block['bbox'], kept['bbox']) > iou_threshold:
                is_duplicate = True
                # Optional: Update text if the "best" one was actually shorter or junk?
                # But we sorted by confidence, so we trust top one more.
                # However, EasyOCR confidence is sometimes weird compared to Tesseract.
                # Let's stick to confidence for now.
                break
        
        if not is_duplicate:
            merged_blocks.append(best_block)
            
    return merged_blocks

def run_tesseract(img):
    """
    Run Tesseract OCR.
    """
    try:
        data = pytesseract.image_to_data(img, config=get_tesseract_config(), output_type=pytesseract.Output.DICT)
        blocks = []
        n_boxes = len(data['text'])
        for i in range(n_boxes):
            text = data['text'][i].strip()
            conf = int(data['conf'][i])
            if text and conf > 0:
                x, y, w, h = data['left'][i], data['top'][i], data['width'][i], data['height'][i]
                
                # Convert to EasyOCR style bbox: [[x,y], [x+w, y], [x+w, y+h], [x, y+h]]
                bbox = [[x, y], [x+w, y], [x+w, y+h], [x, y+h]]
                
                blocks.append({
                    "text": text,
                    "confidence": conf / 100.0, # Normalize to 0-1
                    "bbox": bbox,
                    "source": "tesseract"
                })
        return blocks
    except Exception as e:
        print(f"Tesseract failed (might not be installed): {e}")
        return []

def run_easyocr(img):
    """
    Run EasyOCR.
    """
    try:
        reader = get_easyocr_reader()
        raw = reader.readtext(img)
        blocks = []
        for bbox, text, conf in raw:
             # Ensure bbox is standard list int
            bbox_clean = [[int(p[0]), int(p[1])] for p in bbox]
            blocks.append({
                "text": text,
                "confidence": float(conf),
                "bbox": bbox_clean,
                "source": "easyocr"
            })
        return blocks
    except Exception as e:
        print(f"EasyOCR failed: {e}")
        return []

def extract_text_and_layout(file_path):
    """
    Main entry point.
    Handles PDF logic, Preprocessing, Multi-engine OCR, and Merging.
    """
    ext = os.path.splitext(file_path)[1].lower()
    
    final_blocks = []
    
    # 1. Handle PDF
    if ext == '.pdf':
        pdf_res = pdf_handler.process_pdf_hybrid(file_path)
        if pdf_res['type'] == 'text':
             # It's a digital PDF, just wrapping the text in a dummy block
             # We treat the whole page or chunks as blocks.
             # For simpler compatibility, we might just return one giant block
             # but ideally we want layout. 
             # PdfPlumber is better for layout, PyMuPDF `get_text("dict")` too.
             # For now, simplistic approach:
             return [{
                 "text": pdf_res['content'], 
                 "confidence": 1.0, 
                 "bbox": [[0,0], [0,0], [0,0], [0,0]], # Dummy
                 "source": "digital_pdf"
             }]
        else:
            # It's an image-based PDF.
            # Loop max 10 pages for safety? Or all? User said "Batch Preprocessing" but we are inside one file processing function.
            # We process page-by-page.
            # For this logic, let's just do first 5 pages to avoid timeouts during dev, 
            # or all if it's production. Let's do all but warn.
            
            for i in range(pdf_res['page_count']):
                # Rasterize - Reduced DPI for CPU optimization
                img = pdf_handler.rasterize_pdf_page(file_path, i, dpi=300)
                if img is None: continue
                
                # Convert PIL to CV2
                img_cv = image_processor.load_image(img)
                blocks = process_single_image_hybrid(img_cv)
                final_blocks.extend(blocks)
                
            return final_blocks

    # 2. Handle Image
    else:
        try:
            img = image_processor.load_image(file_path)
            return process_single_image_hybrid(img)
        except Exception as e:
            print(f"Image load failed {file_path}: {e}")
            return []

def process_single_image_hybrid(img, force_ultra_fast=True):
    """
    Run pipeline on a single CV2 image with CPU Optimization.
    force_ultra_fast: If True, uses Tesseract exclusively unless results are extremely poor.
    """
    # 1. Preprocess
    gray_enhanced, binary, _ = image_processor.preprocess_full_pipeline(img)
    
    # 2. Pass 1: Tesseract on Enhanced Gray (Fast Path)
    tess_results = run_tesseract(gray_enhanced)
    
    # Heuristic: If Tesseract finds substantial text, skip EasyOCR.
    # For Ultra-Fast mode, we lower the threshold to trust Tesseract more.
    confidences = [b['confidence'] for b in tess_results]
    avg_conf = sum(confidences) / len(confidences) if confidences else 0
    
    # Ultra-Fast: If we have > 5 blocks, we assume it's good enough for training labels.
    threshold_conf = 0.70 if force_ultra_fast else 0.85
    min_blocks = 5 if force_ultra_fast else 15
    
    if avg_conf > threshold_conf and len(tess_results) >= min_blocks:
        return tess_results
    
    # 3. Slow Path: Multi-Engine Merge (only if Tesseract is really struggling)
    results = [tess_results]
    results.append(run_easyocr(gray_enhanced))
    
    # Skip binary for speed in Ultra-Fast mode unless nearly empty
    if len(results[0]) + len(results[1]) < 3:
        results.append(run_easyocr(binary))
    
    # Merge
    merged = merge_ocr_results(results)
    
    return merged
