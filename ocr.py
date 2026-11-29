"""SmartMed OCR utilities.

EasyOCR-based extraction with image preprocessing and medicine-specific parsing.
Designed to work with app.py:
    analyze_medicine_image(stream)
    extract_medicine_details(text)
"""

import re
from io import BytesIO
from functools import lru_cache

import numpy as np
from PIL import Image, ImageOps, ImageEnhance, ImageFilter


# Common generic medicine names. Extend this list as needed for your dataset.
COMMON_MEDICINES = [
    "Paracetamol", "Acetaminophen", "Ibuprofen", "Cetirizine", "Levocetirizine",
    "Azithromycin", "Amoxicillin", "Clavulanic Acid", "Metformin", "Pantoprazole",
    "Omeprazole", "Rabeprazole", "Amlodipine", "Atorvastatin", "Dolo",
    "Crocin", "Paracip", "Calpol", "Combiflam", "Cough Syrup",
    "Vitamin C", "Multivitamin", "ORS", "Diclofenac", "Montelukast",
    "Fexofenadine", "Ciprofloxacin", "Mefenamic Acid", "Aspirin", "Aceclofenac",
]

KNOWN_BRANDS = [
    "Cipla", "Sun Pharma", "Dr Reddy's", "Abbott", "Pfizer", "Zydus",
    "GSK", "Torrent", "Mankind", "Alkem", "Himalaya", "Micro Labs",
    "Sanofi", "Lupin", "Intas", "Aurobindo", "Emcure", "Aristo",
]

CATEGORY_WORDS = {
    "Tablet": ["tablet", "tablets", "tab"],
    "Capsule": ["capsule", "capsules", "cap"],
    "Syrup": ["syrup", "suspension", "oral liquid"],
    "Injection": ["injection", "injectable"],
    "Cream": ["cream", "ointment", "gel"],
    "Drops": ["drops", "drop"],
    "Powder": ["powder", "sachet"],
}


def _to_pil(image_input):
    if isinstance(image_input, Image.Image):
        image = image_input.copy()
    elif isinstance(image_input, (bytes, bytearray)):
        image = Image.open(BytesIO(image_input))
    else:
        if hasattr(image_input, "seek"):
            image_input.seek(0)
        image = Image.open(image_input)
    return ImageOps.exif_transpose(image).convert("RGB")


@lru_cache(maxsize=1)
def _get_reader():
    import easyocr
    # CPU mode is more compatible with typical Windows installations.
    return easyocr.Reader(["en"], gpu=False, verbose=False)


def _preprocess_variants(image):
    """Make readable versions of the packaging text and label crops."""
    w, h = image.size
    variants = []

    # Original and enlarged image.
    variants.append(image)
    variants.append(image.resize((w * 2, h * 2), Image.Resampling.LANCZOS))

    # The medicine text is commonly on the lower half of a blister photo.
    label_crop = image.crop((0, int(h * 0.40), w, h))
    variants.append(label_crop.resize((label_crop.width * 3, label_crop.height * 3), Image.Resampling.LANCZOS))

    # Focus on the middle label area, excluding some edges/background.
    mid_crop = image.crop((int(w * 0.03), int(h * 0.43), int(w * 0.97), int(h * 0.98)))
    variants.append(mid_crop.resize((mid_crop.width * 3, mid_crop.height * 3), Image.Resampling.LANCZOS))

    for source in (label_crop, mid_crop):
        enlarged = source.resize((source.width * 3, source.height * 3), Image.Resampling.LANCZOS)
        gray = ImageOps.grayscale(enlarged)
        gray = ImageEnhance.Contrast(gray).enhance(2.2)
        gray = ImageEnhance.Sharpness(gray).enhance(2.0)
        variants.append(gray.convert("RGB"))

        # Adaptive-ish thresholding using a global threshold; retain a contrast image too.
        gray2 = ImageOps.grayscale(enlarged)
        gray2 = ImageEnhance.Contrast(gray2).enhance(2.5)
        gray2 = gray2.filter(ImageFilter.UnsharpMask(radius=2, percent=180, threshold=3))
        arr = np.asarray(gray2)
        threshold = int(np.percentile(arr, 58))
        bw = np.where(arr > threshold, 255, 0).astype(np.uint8)
        variants.append(Image.fromarray(bw).convert("RGB"))

    # Remove duplicate dimensions/representations is unnecessary; OCR tries each.
    return variants


def extract_text_from_image(image_input):
    """Run OCR on several preprocessed versions and combine useful text."""
    image = _to_pil(image_input)
    reader = _get_reader()
    collected = []
    seen = set()

    for variant in _preprocess_variants(image):
        try:
            results = reader.readtext(np.asarray(variant), detail=0, paragraph=False)
        except Exception:
            continue
        for item in results or []:
            text = str(item).strip()
            key = re.sub(r"[^a-z0-9]", "", text.lower())
            if text and key and key not in seen:
                seen.add(key)
                collected.append(text)

    return "\n".join(collected)


def clean_ocr_text(text):
    if not text:
        return ""
    text = str(text).replace("\u00a0", " ")
    text = re.sub(r"[|{}<>]", " ", text)
    text = re.sub(r"\s+", " ", text)
    # Common OCR confusions in medicine strength text.
    text = re.sub(r"(?i)\b(\d{2,4})\s*[oO]\s*mg\b", r"\1 0mg", text)
    text = re.sub(r"(?i)\b(\d{2,4})\s*mg\b", r"\1 mg", text)
    return text.strip()


def _normalized(text):
    return re.sub(r"[^a-z0-9]+", "", str(text).lower())


def detect_medicine_name(text):
    raw = clean_ocr_text(text)
    low = raw.lower()

    # Prefer generic/active ingredient names over manufacturer names.
    if re.search(r"\bparacetamol\b|\bparaceta[mn]ol\b|\bparaceta[a-z]*\b", low):
        return "Paracetamol"
    if re.search(r"\bacetaminophen\b", low):
        return "Acetaminophen"

    # Brand/product names that can be read from the packaging.
    for name in COMMON_MEDICINES:
        if name.lower() in low:
            return name

    # Paracip product name may be printed prominently while OCR misses the generic.
    if "paracip" in _normalized(raw):
        return "Paracip"

    # Only use a conservative fallback; avoid mistaking manufacturer names for medicine.
    lines = [line.strip() for line in raw.splitlines() if line.strip()]
    for line in lines:
        cleaned = re.sub(r"[^A-Za-z0-9 -]", "", line).strip()
        if len(cleaned) >= 5 and not any(x in cleaned.lower() for x in ["cipla", "tablet", "mg", "batch", "expiry", "manufact"]):
            if not re.search(r"\d{2,}", cleaned):
                return cleaned.title()
    return ""


def detect_brand(text):
    raw = clean_ocr_text(text)
    low = raw.lower()
    for brand in KNOWN_BRANDS:
        if brand.lower() in low or _normalized(brand) in _normalized(raw):
            return brand
    # Recognize frequent partial OCR of Cipla on this packaging.
    if re.search(r"\bcipl[a-z]?\b", low):
        return "Cipla"
    return ""


def detect_strength(text):
    raw = clean_ocr_text(text)
    # Correct 500mg OCR variants, including 50Omg/5O0mg.
    corrected = re.sub(r"(?i)\b5[0oO]{2}\s*mg\b", "500 mg", raw)
    corrected = re.sub(r"(?i)\b(\d{1,4})\s*(mg|mcg|g|ml|iu)\b", r"\1 \2", corrected)
    match = re.search(r"(?i)\b\d{1,4}(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu)\b", corrected)
    if match:
        value = match.group(0).replace(" ", "")
        return value.lower()
    return ""


def detect_batch_number(text):
    raw = clean_ocr_text(text)
    patterns = [
        r"(?i)(?:batch|b\.\s*no\.?|lot\s*no\.?|lot)\s*[:#-]?\s*([A-Z0-9/-]{3,})",
    ]
    for pattern in patterns:
        match = re.search(pattern, raw)
        if match:
            return match.group(1).strip(" .:-")
    return ""


def detect_expiry_date(text):
    raw = clean_ocr_text(text)
    patterns = [
        r"(?i)(?:exp(?:iry|ires)?|use\s*before)\s*[:.-]?\s*(\d{1,2}[/-]\d{2,4}|\d{2,4}[/-]\d{1,2}|[A-Za-z]{3,9}\s*\d{2,4})",
        r"(?i)\bexp\s*[:.-]?\s*([A-Za-z]{3,9}\s*\d{2,4})\b",
    ]
    for pattern in patterns:
        match = re.search(pattern, raw)
        if match:
            return match.group(1).strip()
    return ""


def detect_category(text):
    low = clean_ocr_text(text).lower()
    for category, words in CATEGORY_WORDS.items():
        if any(word in low for word in words):
            return category
    return "Other"


def extract_medicine_details(text):
    cleaned = clean_ocr_text(text)
    return {
        "name": detect_medicine_name(cleaned),
        "brand": detect_brand(cleaned),
        "strength": detect_strength(cleaned),
        "batch_number": detect_batch_number(cleaned),
        "expiry_date": detect_expiry_date(cleaned),
        "category": detect_category(cleaned),
    }


def analyze_medicine_image(image_input):
    """Public function used by the Streamlit app; returns a predictable result dict."""
    try:
        text = extract_text_from_image(image_input)
        details = extract_medicine_details(text)
        if text:
            return {"success": True, "text": text, "details": details, "error": None}
        return {"success": False, "text": "", "details": details, "error": "No readable text was detected. Try a sharper, closer photo with the label flat and well lit."}
    except Exception as exc:
        return {"success": False, "text": "", "details": {}, "error": str(exc)}
