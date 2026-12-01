"""OCR for scanned (image-only) PDFs. RapidOCR first, Tesseract as fallback. Results cached on disk."""
import hashlib
import numpy as np
import pdfplumber
import config as C

_engine = None
OCR_CACHE = C.CACHE / "ocr"
OCR_CACHE.mkdir(parents=True, exist_ok=True)


def _rapid():
    global _engine
    if _engine is None:
        from rapidocr_onnxruntime import RapidOCR
        _engine = RapidOCR()
    return _engine


def _group_lines(items):
    """items: (y_center, x_left, height, text) -> text with one line per visual row."""
    items.sort(key=lambda t: t[0])
    rows = []
    for yc, x, h, t in items:
        if rows and abs(yc - rows[-1]["y"]) < 0.55 * max(h, rows[-1]["h"]):
            rows[-1]["items"].append((x, t))
            rows[-1]["y"] = (rows[-1]["y"] + yc) / 2
        else:
            rows.append({"y": yc, "h": h, "items": [(x, t)]})
    return "\n".join(" ".join(t for _, t in sorted(r["items"])) for r in rows)


def _ocr_image(img) -> str:
    try:
        result, _ = _rapid()(np.asarray(img.convert("RGB")))
        items = []
        for box, text, _score in (result or []):
            ys, xs = [p[1] for p in box], [p[0] for p in box]
            items.append((sum(ys) / 4, min(xs), max(ys) - min(ys), text))
        return _group_lines(items)
    except ImportError:
        import pytesseract
        return pytesseract.image_to_string(img)


def ocr_pdf(path) -> str:
    key = hashlib.sha1(open(path, "rb").read()).hexdigest()
    cached = OCR_CACHE / f"{key}.txt"
    if cached.exists():
        return cached.read_text()
    with pdfplumber.open(path) as pdf:
        text = "\n".join(_ocr_image(p.to_image(resolution=135).original) for p in pdf.pages)
    cached.write_text(text)
    return text
