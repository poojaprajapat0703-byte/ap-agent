"""Extraction pipeline:  PDF -> pdfplumber (or OCR) -> regex parser -> validate -> [LLM only if invalid]."""
import re
from pathlib import Path
import pdfplumber
import config as C
import db
import learned
import llm_extract
import ocr
import invoice_parser as P
from rapidfuzz import fuzz
from models import ExtractedInvoice
from utils import squash

_CATALOG_NAMES = {squash(d): d for c in C.CATALOG.values() for d, *_ in c["items"]}


def read_text(path):
    with pdfplumber.open(path) as pdf:
        text = "\n".join((p.extract_text() or "") for p in pdf.pages)
    if len(text.strip()) >= 40:
        return text, "digital"
    return ocr.ocr_pdf(path), "ocr"


def _snap_item(desc: str) -> str:
    """Snap to the item master when spacing differs or the OCR text is a near match (>= 90% similar)."""
    if squash(desc) in _CATALOG_NAMES:
        return _CATALOG_NAMES[squash(desc)]
    best = max(_CATALOG_NAMES, key=lambda k: fuzz.ratio(squash(desc), k))
    return _CATALOG_NAMES[best] if fuzz.ratio(squash(desc), best) >= 90 else desc


def clean(inv: ExtractedInvoice, vendor_names) -> ExtractedInvoice:
    """Snap OCR spacing damage to master data (item master, vendor master). Typos are NOT snapped:
    only names that are identical once spaces are ignored."""
    for it in inv.line_items:
        it.description = _snap_item(it.description)
    vmap = {squash(n): n for n in vendor_names}
    if inv.vendor_name:
        inv.vendor_name = vmap.get(squash(inv.vendor_name), inv.vendor_name)
    if inv.invoice_no and re.fullmatch(r"[A-Za-z]{1,4}-\d+", inv.invoice_no):   # OCR heuristic: l/I confusion in prefixes
        pre, num = inv.invoice_no.split("-", 1)
        inv.invoice_no = pre.replace("l", "I").upper() + "-" + num
    return inv


def extract(path, use_llm: bool = True, use_learned: bool = True, vendor_names=None) -> dict:
    path = Path(path)
    if vendor_names is None:
        vendor_names = [v["name"] for v in db.load_masters()["vendors"]]
    text, source = read_text(path)

    def finish(inv):
        inv = clean(inv, vendor_names)
        applied = []
        if use_learned:
            inv, applied = learned.apply(inv)
        return inv, applied

    inv, applied = finish(P.parse_text(text))
    errs = P.validate(inv)
    used_llm, llm_meta, llm_error = False, None, None
    if errs and use_llm:
        try:
            data, llm_meta = llm_extract.extract_with_llm(text, tag=path.name)
            used_llm = True
            if data:
                try:
                    inv2, applied2 = finish(ExtractedInvoice(**data))
                    errs2 = P.validate(inv2)
                    if len(errs2) <= len(errs):
                        inv, errs, applied = inv2, errs2, applied2
                except Exception as e:
                    llm_error = f"LLM output did not fit the schema: {e}"
        except llm_extract.LLMUnavailable as e:
            llm_error = str(e)
    if errs:
        conf = 0.3
    elif used_llm:
        conf = 0.85
    else:
        conf = 0.99 if source == "digital" else 0.90
    return {"file": path.name, "source": source, "text": text, "invoice": inv.model_dump(), "validation_errors": errs,
            "used_llm": used_llm, "llm_meta": llm_meta, "llm_error": llm_error, "extraction_confidence": conf,
            "learned_applied": applied}
