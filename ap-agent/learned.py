"""Learned correction rules. When a reviewer fixes a string field, the (wrong -> right) pair is remembered
and applied to future extractions, so recurring OCR/vendor-name errors stop reaching the review queue."""
import json
import config as C

LEARNABLE = ["vendor_name", "vendor_gstin", "po_number", "invoice_no"]


def _key(v) -> str:
    return "".join(str(v).split()).lower()


def load() -> dict:
    return json.loads(C.LEARNED.read_text()) if C.LEARNED.exists() else {}


def add_rule(field: str, wrong, right):
    if field not in LEARNABLE or not wrong or not right or _key(wrong) == _key(right):
        return
    rules = load()
    rules.setdefault(field, {})[_key(wrong)] = right
    C.LEARNED.write_text(json.dumps(rules, indent=2))


def apply(inv):
    """Return (invoice, [applied rules]). Works on an ExtractedInvoice."""
    rules, applied = load(), []
    for field, mapping in rules.items():
        cur = getattr(inv, field, None)
        if cur and _key(cur) in mapping and mapping[_key(cur)] != cur:
            applied.append(f"{field}: '{cur}' -> '{mapping[_key(cur)]}'")
            setattr(inv, field, mapping[_key(cur)])
    return inv, applied
