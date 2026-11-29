"""
SmartMed registered-reference matcher.

Compares an uploaded medicine image with every saved reference image.
Uses MobileNetV2 feature embeddings (if pretrained weights are available),
multi-crop matching, ORB local features, and optional OCR text similarity.

Scores are similarity indicators, NOT probabilities or proof of medicine identity.
"""

from io import BytesIO
import os
import re
import json
from difflib import SequenceMatcher

import numpy as np
from PIL import Image, ImageOps

# Optional OpenCV feature matcher
try:
    import cv2
except Exception:
    cv2 = None

# Optional TensorFlow image embedding model
_EMBEDDER = None
_EMBEDDER_ERROR = None


def _load_embedder():
    global _EMBEDDER, _EMBEDDER_ERROR
    if _EMBEDDER is not None:
        return _EMBEDDER
    if _EMBEDDER_ERROR is not None:
        return None
    try:
        import tensorflow as tf
        # This may download ImageNet weights the first time it is used.
        base = tf.keras.applications.MobileNetV2(
            input_shape=(224, 224, 3),
            include_top=False,
            pooling="avg",
            weights="imagenet",
        )
        _EMBEDDER = (base, tf)
        return _EMBEDDER
    except Exception as exc:
        _EMBEDDER_ERROR = str(exc)
        return None


def _read_image(source):
    """Accept bytes, a file-like object, or a local path."""
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    elif hasattr(source, "getvalue"):
        raw = source.getvalue()
    elif isinstance(source, str) and os.path.exists(source):
        with open(source, "rb") as f:
            raw = f.read()
    else:
        return None
    try:
        im = Image.open(BytesIO(raw))
        im = ImageOps.exif_transpose(im).convert("RGB")
        return im
    except Exception:
        return None


def _multi_crops(image):
    """Full image plus center and overlapping region crops."""
    w, h = image.size
    if min(w, h) < 20:
        return [image]
    crops = [image]
    # Center crop (square)
    side = min(w, h)
    left, top = (w - side) // 2, (h - side) // 2
    crops.append(image.crop((left, top, left + side, top + side)))
    # Overlapping square crops at 70% of the shorter dimension.
    side2 = max(20, int(min(w, h) * 0.70))
    side2 = min(side2, w, h)
    positions = [
        (0, 0),
        (w - side2, 0),
        (0, h - side2),
        (w - side2, h - side2),
        ((w - side2) // 2, (h - side2) // 2),
    ]
    for x, y in positions:
        crops.append(image.crop((x, y, x + side2, y + side2)))
    return crops


def _embedding(image):
    loaded = _load_embedder()
    if loaded is None:
        return None
    model, tf = loaded
    try:
        arr = np.asarray(image.resize((224, 224)), dtype=np.float32)
        arr = np.expand_dims(arr, 0)
        arr = tf.keras.applications.mobilenet_v2.preprocess_input(arr)
        vec = model.predict(arr, verbose=0)[0].astype(np.float32)
        norm = np.linalg.norm(vec)
        return vec / norm if norm else vec
    except Exception:
        return None


def _best_embedding_similarity(query_img, ref_img):
    """Maximum cosine similarity across query/reference crops."""
    q_vecs = [_embedding(c) for c in _multi_crops(query_img)]
    r_vecs = [_embedding(c) for c in _multi_crops(ref_img)]
    q_vecs = [v for v in q_vecs if v is not None]
    r_vecs = [v for v in r_vecs if v is not None]
    if not q_vecs or not r_vecs:
        return None
    sims = [float(np.dot(q, r)) for q in q_vecs for r in r_vecs]
    # ImageNet feature cosine can be broad; keep a raw score for transparent ranking.
    return max(sims)


def _orb_similarity(query_img, ref_img):
    if cv2 is None:
        return None
    try:
        q = cv2.cvtColor(np.asarray(query_img), cv2.COLOR_RGB2GRAY)
        r = cv2.cvtColor(np.asarray(ref_img), cv2.COLOR_RGB2GRAY)
        orb = cv2.ORB_create(nfeatures=1200)
        qkp, qdes = orb.detectAndCompute(q, None)
        rkp, rdes = orb.detectAndCompute(r, None)
        if qdes is None or rdes is None or len(qkp) < 4 or len(rkp) < 4:
            return 0.0
        matcher = cv2.BFMatcher(cv2.NORM_HAMMING, crossCheck=True)
        matches = matcher.match(qdes, rdes)
        if not matches:
            return 0.0
        matches = sorted(matches, key=lambda m: m.distance)
        good = [m for m in matches if m.distance < 64]
        # Normalize by the smaller keypoint set to avoid favoring large images.
        denom = max(1, min(len(qkp), len(rkp)))
        return float(min(1.0, len(good) / denom))
    except Exception:
        return None


def _normalize_text(text):
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def _text_similarity(query_text, medicine):
    if not query_text:
        return 0.0
    names = [
        medicine.get("name", ""),
        medicine.get("brand", ""),
        medicine.get("strength", ""),
    ]
    q = _normalize_text(query_text)
    best = 0.0
    for name in names:
        n = _normalize_text(name)
        if len(n) >= 4:
            if n in q:
                best = max(best, 1.0)
            else:
                best = max(best, SequenceMatcher(None, q, n).ratio())
    return best


def _extract_ocr_text(image):
    """Optional OCR through the project's existing ocr.py."""
    try:
        from ocr import analyze_medicine_image
        result = analyze_medicine_image(BytesIO(image_bytes(image)))
        if result and result.get("success"):
            return result.get("text", "") or ""
    except Exception:
        pass
    return ""


def image_bytes(image):
    buffer = BytesIO()
    image.save(buffer, format="JPEG", quality=92)
    return buffer.getvalue()


def match_registered_medicines(uploaded_image, medicines, get_images_fn):
    """
    Returns a list of ranked candidates:
    [{
      medicine: medicine-row,
      score: 0..100 similarity indicator,
      embedding: raw cosine (or None),
      orb: 0..1,
      text: 0..1,
      matched_reference: path,
      notes: [...]
    }]
    """
    query_img = _read_image(uploaded_image)
    if query_img is None:
        return {"success": False, "error": "Could not read the uploaded image.", "matches": []}

    query_text = _extract_ocr_text(query_img)
    ranked = []

    for med in medicines or []:
        paths = get_images_fn(med) or []
        best = {"embedding": None, "orb": None, "text": 0.0, "path": None}
        for path in paths:
            ref_img = _read_image(path)
            if ref_img is None:
                continue

            emb = _best_embedding_similarity(query_img, ref_img)
            orb = _orb_similarity(query_img, ref_img)

            # Compare text against medicine fields using OCR from query.
            txt = _text_similarity(query_text, med)

            # Track the best image candidate; OCR is added at medicine level.
            image_score = 0.0
            components = []
            if emb is not None:
                # Convert cosine from a broad feature space to a bounded ranking value.
                emb_rank = max(0.0, min(1.0, (emb + 1.0) / 2.0))
                components.append((0.72, emb_rank))
            if orb is not None:
                components.append((0.28, max(0.0, min(1.0, orb))))
            if components:
                image_score = sum(w * v for w, v in components) / sum(w for w, _ in components)
            if image_score > best.get("image_score", -1):
                best = {"embedding": emb, "orb": orb, "text": txt,
                        "path": path, "image_score": image_score}

        if best.get("image_score", -1) < 0:
            best["image_score"] = 0.0

        # OCR contributes only when text was actually detected.
        visual = best["image_score"]
        if query_text.strip():
            combined = 0.82 * visual + 0.18 * best["text"]
        else:
            combined = visual

        ranked.append({
            "medicine": med,
            "score": round(max(0.0, min(1.0, combined)) * 100, 1),
            "visual_score": round(max(0.0, min(1.0, visual)) * 100, 1),
            "embedding": best["embedding"],
            "orb": best["orb"],
            "text": round(best["text"] * 100, 1),
            "matched_reference": best["path"],
        })

    ranked.sort(key=lambda x: x["score"], reverse=True)
    return {"success": True, "query_text": query_text, "matches": ranked,
            "embedder_available": _load_embedder() is not None,
            "embedder_error": _EMBEDDER_ERROR}


def match_label(score):
    """Conservative wording; score is similarity, not confidence."""
    if score >= 75:
        return "Strong visual similarity"
    if score >= 55:
        return "Possible visual match"
    return "Weak match — cannot confirm"
