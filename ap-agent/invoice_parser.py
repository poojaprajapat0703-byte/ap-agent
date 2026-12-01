"""Regex-first invoice parser + validation. No LLM, no cost. Handles the 3 invoice layouts."""
import re
import config as C
from models import ExtractedInvoice, LineItem
from utils import GSTIN_RE, is_valid_gstin, parse_amount, parse_date

AMT = r"[\d,]+\.\d{2}"
DATE_PAT = r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{4}|\d{1,2}[\s\-]*[A-Za-z]{3,9}[\s\-,]*\d{4})"
ROW_QTY_RATE = re.compile(rf"^(\d+)\s+(.+?)\s+(\d{{4,8}})\s+(\d+)\s+({AMT})\s+({AMT})$")      # template A
ROW_RATE_QTY = re.compile(rf"^(\d+)\s+(.+?)\s+(\d{{4,8}})\s+({AMT})\s+(\d+)\s+({AMT})$")      # template B
ROW_X = re.compile(rf"^(.+?)\s*\(HSN\s*(\d{{4,8}})\)\s*(\d+)\s*[x\u00d7X]\s*({AMT})\s*=\s*({AMT})$")  # template C
TAX_LINE = re.compile(rf"^(CGST|SGST|UTGST|IGST)\s*(?:@\s*|\()\s*([\d.]+)\s*%\)?\s*:?\s*(?:Rs\.?\s*)?({AMT})\s*$", re.M | re.I)


def _find(pattern, text, flags=re.M | re.I):
    m = re.search(pattern, text, flags)
    return m.group(1).strip() if m else None


def _line_items(lines):
    items = []
    for l in lines:
        try:
            if m := ROW_QTY_RATE.match(l):
                _, d, h, q, r, a = m.groups()
            elif m := ROW_RATE_QTY.match(l):
                _, d, h, r, q, a = m.groups()
            elif m := ROW_X.match(l):
                d, h, q, r, a = m.groups()
            else:
                continue
            items.append(LineItem(description=d.strip(), hsn=h, qty=int(q), unit_price=parse_amount(r), amount=parse_amount(a)))
        except Exception:
            continue
    return items


def parse_text(text: str) -> ExtractedInvoice:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    t = "\n".join(lines)

    vendor = _find(r"^(?:Supplier|From|Seller|Sold\s*By)\s*:\s*(.+)$", t)
    if not vendor:
        for i, l in enumerate(lines[:-1]):
            if re.fullmatch(r"TAX\s*INVOICE", l, re.I):
                vendor = lines[i + 1]
                break

    gstin = next((g for g in GSTIN_RE.findall(t) if g != C.BUYER["gstin"]), None)
    inv_no = _find(r"(?:Invoice\s*No\.?|Invoice\s*#)\s*[:#]?\s*([A-Z0-9][A-Z0-9/\-]+)", t)
    date = parse_date(_find(rf"Dat(?:e|ed)\s*:\s*{DATE_PAT}", t))
    po = _find(r"\b(PO-[A-Z0-9]{2,}-[A-Z0-9]{3,})\b", t, re.M)
    subtotal = _find(rf"^(?:Sub\s*Total|Taxable\s*Value|Net\s*Amount)\b[^\d\n]*?({AMT})\s*$", t)
    total = _find(rf"^(?:Grand\s*Total|Total\s*Payable|Total)\b(?!\s*Taxable)[^\d\n]*?({AMT})\s*$", t)

    taxes = TAX_LINE.findall(t)
    tax_type = rate = tax_amt = None
    if taxes:
        kinds = {k.upper() for k, _, _ in taxes}
        tax_type = "IGST" if "IGST" in kinds else "CGST_SGST"
        rate = sum(float(r) for _, r, _ in taxes)
        tax_amt = round(sum(parse_amount(a) for _, _, a in taxes), 2)

    return ExtractedInvoice(invoice_no=inv_no, invoice_date=date, vendor_name=vendor, vendor_gstin=gstin, po_number=po,
                            line_items=_line_items(lines), subtotal=parse_amount(subtotal) if subtotal else None,
                            tax_type=tax_type, gst_rate=rate, tax_amount=tax_amt, total=parse_amount(total) if total else None)


REQUIRED = ["invoice_no", "invoice_date", "vendor_name", "vendor_gstin", "po_number", "line_items",
            "subtotal", "tax_type", "gst_rate", "tax_amount", "total"]


def validate(inv: ExtractedInvoice) -> list[str]:
    """Return a list of problems. Empty list == extraction is trustworthy (no LLM needed)."""
    errs = [f"missing {f}" for f in REQUIRED if getattr(inv, f) in (None, "", [])]
    if inv.vendor_gstin and not is_valid_gstin(inv.vendor_gstin):
        errs.append("vendor GSTIN fails format/checksum")
    tol = C.TOTAL_PASS
    for it in inv.line_items:
        if abs(it.qty * it.unit_price - it.amount) > tol:
            errs.append(f"line '{it.description}': qty x rate != amount")
    if inv.line_items and inv.subtotal is not None and abs(sum(i.amount for i in inv.line_items) - inv.subtotal) > tol:
        errs.append("sum of lines != subtotal")
    if None not in (inv.subtotal, inv.gst_rate, inv.tax_amount) and abs(inv.subtotal * inv.gst_rate / 100 - inv.tax_amount) > tol:
        errs.append("tax amount != subtotal x rate")
    if None not in (inv.subtotal, inv.tax_amount, inv.total) and abs(inv.subtotal + inv.tax_amount - inv.total) > tol:
        errs.append("subtotal + tax != total")
    return errs
