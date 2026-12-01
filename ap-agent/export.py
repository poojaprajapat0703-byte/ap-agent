"""Export approved invoices to CSV (and optionally Google Sheets via gspread)."""
import csv
import os
from datetime import datetime
import config as C
import db

COLUMNS = ["invoice_file", "invoice_no", "invoice_date", "vendor_name", "vendor_gstin", "po_number",
           "subtotal", "gst_rate", "tax_amount", "total", "decision", "confidence"]


def approved_rows():
    rows = []
    for r in db.list_results():
        decision = "approved (reviewer)" if r["reviewer_status"] == "approved" else "auto-approved" if r["status"] == "auto_approve" and not r["reviewer_status"] else None
        if decision:
            inv = r["extraction"]
            rows.append({"invoice_file": r["invoice_file"], **{k: inv.get(k) for k in COLUMNS[1:10]}, "decision": decision, "confidence": r["confidence"]})
    return rows


def to_csv(path=None) -> str:
    path = path or C.EXPORTS / f"approved_{datetime.now():%Y%m%d_%H%M%S}.csv"
    rows = approved_rows()
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS); w.writeheader(); w.writerows(rows)
    return str(path)


def to_google_sheet() -> str:
    """Needs GOOGLE_SERVICE_ACCOUNT_JSON (path to key file) and GOOGLE_SHEET_ID; share the sheet with the service account."""
    import gspread
    gc = gspread.service_account(filename=os.environ["GOOGLE_SERVICE_ACCOUNT_JSON"])
    ws = gc.open_by_key(os.environ["GOOGLE_SHEET_ID"]).sheet1
    rows = approved_rows()
    ws.clear()
    ws.update([COLUMNS] + [[r[c] for c in COLUMNS] for r in rows])
    return f"{len(rows)} rows written to Google Sheet"
