"""3-way match (invoice vs PO vs goods receipt) + vendor, duplicate, GST and arithmetic checks.
Each invoice gets: status (auto_approve / needs_review / reject), confidence, per-check results."""
import config as C
from models import Check, ExtractedInvoice, MatchResult
from utils import norm_name, name_score

RANK = {"pass": 0, "review": 1, "reject": 2}
WEIGHTS = {"Extraction": 2, "Vendor": 2, "Duplicate": 2, "PO": 1.5, "Price": 2, "Quantity": 2, "GST": 1.5, "Totals": 1}
SCORE = {"pass": 1.0, "review": 0.5, "reject": 0.0}


def _vendor(inv, masters):
    by_gstin = {v["gstin"]: v for v in masters["vendors"]}
    v = by_gstin.get(inv.vendor_gstin)
    if v:
        s = name_score(inv.vendor_name, v["name"])
        if s >= C.VENDOR_PASS:
            return v, Check(name="Vendor", status="pass", detail=f"'{inv.vendor_name}' matches vendor master ({s:.0f}% similar)")
        if s >= C.VENDOR_REVIEW:
            return v, Check(name="Vendor", status="review",
                            detail=f"Name '{inv.vendor_name}' is {s:.0f}% similar to '{v['name']}' (GSTIN matches) - likely a typo")
        return v, Check(name="Vendor", status="review", detail=f"GSTIN belongs to '{v['name']}' but invoice says '{inv.vendor_name}' ({s:.0f}%)")
    best = max(masters["vendors"], key=lambda x: name_score(inv.vendor_name, x["name"]), default=None)
    s = name_score(inv.vendor_name, best["name"]) if best else 0
    if best and s >= C.VENDOR_REVIEW:
        return best, Check(name="Vendor", status="review", detail=f"GSTIN {inv.vendor_gstin} not in master, but name is {s:.0f}% similar to '{best['name']}'")
    return None, Check(name="Vendor", status="reject", detail=f"Vendor '{inv.vendor_name}' (GSTIN {inv.vendor_gstin}) is not in the vendor master")


def _duplicate(inv, seen):
    for s in seen:
        if s["vendor_gstin"] == inv.vendor_gstin and norm_name(s["invoice_no"]) == norm_name(inv.invoice_no):
            return Check(name="Duplicate", status="reject", detail=f"Same vendor and invoice number {inv.invoice_no} already processed ({s['file']})")
    for s in seen:
        if s["vendor_gstin"] == inv.vendor_gstin and abs((s["total"] or 0) - inv.total) < 0.01:
            return Check(name="Duplicate", status="review", detail=f"Same vendor and total {inv.total:,.2f} as {s['invoice_no']} ({s['file']}) but a different invoice number")
    return Check(name="Duplicate", status="pass", detail="No earlier invoice with the same number or amount")


def _po(inv, vendor, masters):
    po = masters["pos"].get(inv.po_number)
    if not po:
        return None, Check(name="PO", status="reject", detail=f"PO {inv.po_number} not found")
    if vendor and po["vendor_id"] != vendor["vendor_id"]:
        return po, Check(name="PO", status="reject", detail=f"PO {inv.po_number} belongs to a different vendor")
    return po, Check(name="PO", status="pass", detail=f"PO {inv.po_number} found for this vendor")


def _price(inv, po):
    worst, notes = "pass", []
    for it in inv.line_items:
        line = next((l for l in po["lines"] if norm_name(l["description"]) == norm_name(it.description)), None) \
            or next((l for l in po["lines"] if l["hsn"] == it.hsn), None)
        if not line:
            worst = max(worst, "review", key=RANK.get)
            notes.append(f"'{it.description}' is not on the PO")
            continue
        pct = abs(it.unit_price - line["unit_price"]) / line["unit_price"] * 100
        if pct > C.PRICE_PASS_PCT:
            st = "review" if pct <= C.PRICE_REVIEW_PCT else "reject"
            worst = max(worst, st, key=RANK.get)
            notes.append(f"{it.description}: unit price {it.unit_price:,.2f} vs PO {line['unit_price']:,.2f} ({(it.unit_price / line['unit_price'] - 1) * 100:+.1f}%, tolerance {C.PRICE_PASS_PCT:g}%)")
    return Check(name="Price", status=worst, detail="; ".join(notes) or "All unit prices within tolerance of the PO")


def _qty(inv, po_no, masters):
    grns = masters["grns"].get(po_no)
    if not grns:
        return Check(name="Quantity", status="reject", detail=f"No goods receipt found for {po_no}")
    received = {}
    for g in grns:
        for l in g["lines"]:
            received[norm_name(l["description"])] = received.get(norm_name(l["description"]), 0) + l["qty"]
    worst, notes = "pass", []
    for it in inv.line_items:
        rec = received.get(norm_name(it.description))
        if rec is None:
            worst = max(worst, "review", key=RANK.get); notes.append(f"'{it.description}' has no goods receipt line"); continue
        if it.qty > rec:
            pct = (it.qty - rec) / max(rec, 1) * 100
            st = "review" if pct <= C.QTY_REVIEW_PCT else "reject"
            worst = max(worst, st, key=RANK.get)
            notes.append(f"{it.description}: invoiced {it.qty} but only {rec} received (+{pct:.1f}%)")
    return Check(name="Quantity", status=worst, detail="; ".join(notes) or "Invoiced quantities do not exceed goods received")


def _gst(inv, vendor):
    expected = {C.HSN_GST.get(i.hsn) for i in inv.line_items}
    if None in expected:
        return Check(name="GST", status="review", detail="An HSN code on the invoice is not in the GST rate table")
    if len(expected) > 1 or inv.gst_rate != next(iter(expected)):
        return Check(name="GST", status="reject", detail=f"GST charged at {inv.gst_rate:g}% but HSN rules say {', '.join(f'{e:g}%' for e in sorted(expected))}")
    if vendor:
        inter = vendor["state_code"] != C.BUYER["state_code"]
        if (inv.tax_type == "IGST") != inter:
            return Check(name="GST", status="review", detail=f"Tax type {inv.tax_type} looks wrong for a {'inter' if inter else 'intra'}-state supply")
    return Check(name="GST", status="pass", detail=f"{inv.gst_rate:g}% matches the HSN rate ({inv.tax_type})")


def _totals(inv):
    gap = max(abs(sum(i.amount for i in inv.line_items) - inv.subtotal), abs(inv.subtotal + inv.tax_amount - inv.total))
    if gap <= C.TOTAL_PASS:
        return Check(name="Totals", status="pass", detail="Lines, tax and total tie out")
    return Check(name="Totals", status="review" if gap <= C.TOTAL_REVIEW else "reject", detail=f"Arithmetic gap of {gap:,.2f}")


def explain(status, checks):
    bad = [c for c in checks if c.status != "pass"]
    if not bad:
        return f"All {len(checks)} checks passed."
    head = {"needs_review": "Needs review", "reject": "Reject"}[status]
    return head + ": " + " | ".join(f"[{c.name}] {c.detail}" for c in sorted(bad, key=lambda c: -RANK[c.status]))


def match(extraction: dict, masters: dict, seen: list) -> dict:
    """extraction: output of pipeline.extract (or {'invoice':..., 'extraction_confidence':..., 'validation_errors':...})."""
    inv = ExtractedInvoice(**extraction["invoice"])
    conf0, errs = extraction["extraction_confidence"], extraction.get("validation_errors", [])
    checks = []
    if errs:
        checks.append(Check(name="Extraction", status="review", detail="Could not fully validate extraction: " + "; ".join(errs)))
        try:
            vendor, c = _vendor(inv, masters) if inv.vendor_gstin and inv.vendor_name else (None, None)
            if c:
                checks.append(c)
        except Exception:
            pass
    else:
        vendor, c = _vendor(inv, masters); checks.append(c)
        checks.append(_duplicate(inv, seen))
        po, c = _po(inv, vendor, masters); checks.append(c)
        if po:
            checks.append(_price(inv, po))
            checks.append(_qty(inv, inv.po_number, masters))
        checks.append(_gst(inv, vendor))
        checks.append(_totals(inv))
    worst = max((c.status for c in checks), key=RANK.get)
    wsum = sum(WEIGHTS[c.name] for c in checks)
    conf = round(conf0 * sum(SCORE[c.status] * WEIGHTS[c.name] for c in checks) / wsum, 3)
    status = {"pass": "auto_approve", "review": "needs_review", "reject": "reject"}[worst]
    if status == "auto_approve" and conf < C.AUTO_APPROVE_MIN_CONF:
        status = "needs_review"
        checks.append(Check(name="Confidence", status="review", detail=f"Confidence {conf:.2f} is below the auto-approve threshold"))
    return MatchResult(status=status, confidence=conf, checks=checks, explanation=explain(status, checks)).model_dump()
