"""Application service layer used by the Streamlit app and the MCP server."""
import json
from pathlib import Path
import config as C
import db
import export
import invoice_parser
from models import ExtractedInvoice
from pydantic import ValidationError
import feedback
import llm_extract
import matcher
import pipeline


def ensure_data():
    has_pdfs = any(C.INVOICES.glob("*.pdf"))
    if db.has_data() and has_pdfs:
        return
    files = [C.DATA / "vendors.json", C.DATA / "pos.json", C.DATA / "grns.json", C.GROUND_TRUTH]
    if has_pdfs and all(f.exists() for f in files):      # committed data: just rebuild the database
        db.seed_masters(json.load(open(files[0])), json.load(open(files[1])), json.load(open(files[2])))
        return
    import generate_data
    generate_data.main()


def _seen(exclude_file):
    return [{"file": r["invoice_file"], "vendor_gstin": r["extraction"].get("vendor_gstin"),
             "invoice_no": r["extraction"].get("invoice_no") or "", "total": r["extraction"].get("total")}
            for r in db.list_results() if r["invoice_file"] != exclude_file and r["extraction"].get("invoice_no")]


def process_file(path, use_llm=True) -> dict:
    path = Path(path)
    ext = pipeline.extract(path, use_llm=use_llm)
    m = matcher.match(ext, db.load_masters(), _seen(path.name))
    db.save_result(path.name, ext, m)
    return {"extraction": ext, "match": m}


def process_all(use_llm=True):
    db.clear_results()
    return [process_file(p, use_llm) for p in sorted(C.INVOICES.glob("*.pdf"))]


def review_queue(include_reject=True):
    keep = ("needs_review", "reject") if include_reject else ("needs_review",)
    return [r for r in db.list_results() if r["status"] in keep and not r["reviewer_status"]]


def apply_review(invoice_file: str, decision: str, corrected: dict | None = None) -> dict:
    """decision: 'approved' | 'rejected'. If `corrected` differs from the extraction, it is saved as a
    test case + learned rule and the invoice is re-matched with the corrected values."""
    r = db.get_result(invoice_file)
    if not r:
        raise ValueError(f"{invoice_file} has not been processed")
    inv = {**r["extraction"], **(corrected or {})}
    try:
        errs = invoice_parser.validate(ExtractedInvoice(**inv))      # re-validate: the reviewer may not have fixed everything
    except ValidationError as e:
        raise ValueError(f"Corrected values are not valid: {e.errors()[0]['loc']} {e.errors()[0]['msg']}")
    changes = feedback.save_correction(invoice_file, r["extraction"], inv) if corrected else {}
    ext = {"invoice": inv, "extraction_confidence": 1.0 if (changes and not errs) else r["extraction_confidence"], "validation_errors": errs}
    m = matcher.match(ext, db.load_masters(), _seen(invoice_file))
    db.update_after_review(invoice_file, inv, m, decision)
    return {"changes": changes, "match": m}


DEMO = C.DATA / "demo_results.json"


def save_demo_snapshot():
    DEMO.write_text(json.dumps(db.list_results()))


def load_demo() -> int:
    """Load precomputed results: visitors can explore the app without spending any API quota."""
    rows = json.loads(DEMO.read_text())
    db.restore_rows(rows)
    return len(rows)


def metrics() -> dict:
    rows = db.list_results()
    n = len(rows)
    out = {"processed": n, "auto_approve": sum(r["status"] == "auto_approve" for r in rows),
           "needs_review": sum(r["status"] == "needs_review" for r in rows), "reject": sum(r["status"] == "reject" for r in rows),
           "pending_review": len(review_queue()), "used_llm": sum(bool(r["used_llm"]) for r in rows),
           "llm": db.llm_stats(), "eval": json.loads(C.EVAL_RESULTS.read_text()) if C.EVAL_RESULTS.exists() else None}
    return out


explain_with_llm = llm_extract.explain_with_llm
export_csv = export.to_csv
