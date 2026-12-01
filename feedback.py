"""Learning loop: reviewer corrections -> test_cases.json (regression suite) + learned rules."""
import json
from datetime import datetime
import config as C
import learned

EDITABLE = ["invoice_no", "invoice_date", "vendor_name", "vendor_gstin", "po_number", "subtotal", "gst_rate", "tax_amount", "total", "line_items"]


def load_cases():
    return json.loads(C.TEST_CASES.read_text()) if C.TEST_CASES.exists() else []


def save_correction(invoice_file: str, original: dict, corrected: dict) -> dict:
    """Store every changed field. String fields also become learned rules. Returns {field: {wrong, right}}."""
    changes = {f: {"wrong": original.get(f), "right": corrected.get(f)} for f in EDITABLE if original.get(f) != corrected.get(f)}
    if not changes:
        return {}
    cases = [c for c in load_cases() if c["invoice_file"] != invoice_file]
    cases.append({"invoice_file": invoice_file, "corrections": changes, "saved_at": datetime.now().isoformat(timespec="seconds")})
    C.TEST_CASES.write_text(json.dumps(cases, indent=2))
    for f, ch in changes.items():
        learned.add_rule(f, ch["wrong"], ch["right"])
    return changes
