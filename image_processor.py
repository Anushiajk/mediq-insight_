import cv2
import numpy as np
import warnings
from PIL import Image

def load_image(image_source):
    """
    Load an image from a path or PIL Image to a numpy array (cv2 format).
    """
    if isinstance(image_source, str):
        img = cv2.imread(image_source)
        if img is None:
            raise ValueError(f"Could not load image from {image_source}")
    elif isinstance(image_source, Image.Image):
        img = np.array(image_source)
        # PIL is RGB, OpenCV is BGR
        if len(img.shape) == 3:
            img = cv2.cvtColor(img, cv2.COLOR_RGB2BGR)
    elif isinstance(image_source, np.ndarray):
        img = image_source
    else:
        raise ValueError(f"Unsupported image format: {type(image_source)}")
        
    return img

def to_grayscale(img):
    if len(img.shape) == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img

def ensure_dpi(img, target_width=1500):
    """
    Upscale image if it's too small to simulate higher DPI.
    Heuristic: Standard A4 at 300DPI is ~2480px width.
    If width < target_width, upscale.
    """
    h, w = img.shape[:2]
    if w < target_width:
        scale = target_width / w
        new_w = int(w * scale)
        new_h = int(h * scale)
        return cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_CUBIC)
    return img

def apply_clahe(img, clip_limit=2.0, tile_grid_size=(8,8)):
    """
    Contrast Limited Adaptive Histogram Equalization.
    Expects grayscale image.
    """
    gray = to_grayscale(img)
    clahe = cv2.createCLAHE(clipLimit=clip_limit, tileGridSize=tile_grid_size)
    return clahe.apply(gray)

def denoise_bilateral(img, d=9, sigma_color=75, sigma_space=75):
    """
    Bilateral filter removes noise but preserves edges (good for text).
    """
    return cv2.bilateralFilter(img, d, sigma_color, sigma_space)

def morphological_cleanup(img, kernel_size=(2,2)):
    """
    Morphological operations to remove speckles / join broken text.
    Expects a binary-like or grayscale image.
    """
    # If image is color, this might not make sense directly, usually applied on thresholded or grayscale
    if len(img.shape) == 3:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, kernel_size)
    # Morph Close: Dilation followed by Erosion (fills gaps)
    return cv2.morphologyEx(img, cv2.MORPH_CLOSE, kernel)

def deskew_hough(img):
    """
    Deskew using Hough Line Transform.
    """
    gray = to_grayscale(img)
    # Edges
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    
    # Probabilistic Hough Transform
    lines = cv2.HoughLinesP(edges, 1, np.pi/180, threshold=100, minLineLength=100, maxLineGap=10)
    
    if lines is None:
        return img
    
    angles = []
    for line in lines:
        x1, y1, x2, y2 = line[0]
        # Calculate angle in degrees
        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        # We only care about small skew angles (e.g., -45 to 45), ignore vertical/horizontal lines
        if -45 < angle < 45:
             angles.append(angle)
    
    if not angles:
        return img
    
    median_angle = np.median(angles)
    
    # If skew is negligible, return original
    if abs(median_angle) < 0.5:
        return img
        
    (h, w) = img.shape[:2]
    center = (w // 2, h // 2)
    M = cv2.getRotationMatrix2D(center, median_angle, 1.0)
    rotated = cv2.warpAffine(img, M, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    
    return rotated

def sharpen_image(img):
    """
    Apply a sharpening filter to enhance text edges.
    """
    kernel = np.array([[-1,-1,-1], [-1,9,-1], [-1,-1,-1]])
    return cv2.filter2D(img, -1, kernel)

def adaptive_threshold(img):
    """
    Apply adaptive thresholding for robust binarization.
    Useful for uneven lighting or shadows.
    """
    gray = to_grayscale(img)
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 11, 2)

def preprocess_full_pipeline(image_source):
    """
    Apply the standard enhancement pipeline:
    Load -> Sharpe -> DPI Check -> Denoise -> Deskew -> CLAHE / Adaptive Thresh
    Returns:
        gray_enhanced: Best single-channel image for OCR
        binary: Binarized version (Adaptive Threshold)
        original: Original loaded (resized/deskewed)
    """
    img = load_image(image_source)
    
    # 1. Sharpen edges first to keep text distinct
    img = sharpen_image(img)
    
    # 2. Upscale if needed
    img = ensure_dpi(img)
    
    # 3. Deskew
    img = deskew_hough(img)
    
    # 4. Denoise (Bilateral)
    img_denoised = denoise_bilateral(img)
    
    # 5. Grayscale & Contrast
    gray = to_grayscale(img_denoised)
    gray_enhanced = apply_clahe(gray)
    
    # 6. Binarization (Often best for Tesseract)
    binary = adaptive_threshold(img_denoised)
    
    return gray_enhanced, binary, img
