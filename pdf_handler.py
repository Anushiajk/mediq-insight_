import fitz  # PyMuPDF
from pdf2image import convert_from_path
import os
import numpy as np
from PIL import Image

def get_pdf_text_density(pdf_path):
    """
    Check if PDF has embedded text.
    Returns:
        density (float): average characters per page.
        raw_text (str): Extracted text if any.
    """
    doc = fitz.open(pdf_path)
    text = ""
    for page in doc:
        text += page.get_text()
    
    if len(doc) == 0:
        return 0.0, ""
        
    avg_chars = len(text) / len(doc)
    return avg_chars, text

def rasterize_pdf_page(pdf_path, page_num, dpi=400):
    """
    Convert a specific PDF page to a PIL Image using pdf2image.
    page_num is 0-indexed in our logic, but pdf2image expects list handling or slice.
    """
    # pdf2image uses 1-based indexing if we ask for `first_page`=X, `last_page`=X
    # BUT easier to just convert specific page.
    
    try:
        images = convert_from_path(
            pdf_path, 
            dpi=dpi, 
            first_page=page_num+1, 
            last_page=page_num+1
        )
        if images:
            return images[0]
    except Exception as e:
        print(f"Error rasterizing PDF {pdf_path} page {page_num}: {e}")
        return None
    return None

def process_pdf_hybrid(pdf_path, text_density_threshold=100.0):
    """
    Process a PDF file.
    Strategy:
    1. Check if it has enough extractable text. If yes -> Return text directly.
    2. If no (scanned) -> Convert all pages to images for OCR.
    
    Returns:
        result (dict): {
            "type": "text" or "image",
            "content": str (if text) or list of PIL Images (if image)
        }
    """
    density, extracted_text = get_pdf_text_density(pdf_path)
    
    if density > text_density_threshold:
        return {
            "type": "text",
            "content": extracted_text,
            "page_count": 1 # Simplified, or we could count actual pages
        }
    else:
        # It's scanned or low-text, rasterize all pages
        doc = fitz.open(pdf_path)
        page_count = len(doc)
        images = []
        # We can do this lazily or eagerly. Let's do eagerly for now, but careful with RAM.
        # Actually, let's just return the info that it needs rasterization, 
        # and let the caller handle rasterization page-by-page to save memory if needed.
        # For now, let's just use fitz to render, it's often faster than pdf2image wrapper,
        # BUT user specifically asked for High-Res Conversion (400-600DPI). 
        # pdf2image wraps poppler which is high quality.
        
        # Let's return a generator or list logic
        return {
            "type": "image",
            "page_count": page_count,
            # We don't return images here to avoid loading massive PDFs into RAM at once.
            # The caller will loop relevant pages.
        }
