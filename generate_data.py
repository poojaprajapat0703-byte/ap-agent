"""Generate the fake 'Sharma Distributors' dataset: vendors, POs, goods receipts, 60 invoice PDFs
(15 made to look scanned), 25 planted problems, and ground_truth.json. Deterministic (SEED)."""
import json
import random
import string
from datetime import date, timedelta

import numpy as np
import pdfplumber
from faker import Faker
from PIL import Image, ImageFilter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import config as C
import db
from utils import inr, make_gstin, name_score

SEED = 42
N_SCANNED = 15
VENDOR_NAMES = [  # 4 grocery, 4 electronics, 3 stationery, 4 household
    "Gupta Agro Foods Pvt Ltd", "Mehta Grains and Spices", "Jain Wholesale Traders", "Agarwal Edible Oil Mills",
    "Bansal Electronics Pvt Ltd", "Kapoor Digital Supplies", "Verma Power Systems Ltd", "Singhal Mobile Accessories",
    "Khandelwal Stationers Pvt Ltd", "Oswal Paper Mart", "Rathi Office Supplies",
    "Maheshwari Home Care Products", "Goyal Cleaning Solutions", "Saraf Household Mart", "Tiwari Hygiene Products"]
CATEGORIES = ["Grocery"] * 4 + ["Electronics"] * 4 + ["Stationery"] * 3 + ["Household"] * 4
UNKNOWN_NAMES = ["Zenith Trading Company", "Patel Brothers Enterprises", "Royal Mart Suppliers", "Skyline Imports Pvt Ltd"]
STATE_POOL = ["08", "08", "08", "07", "24", "27", "09", "06"]
STATES = {"08": "Rajasthan", "07": "Delhi", "24": "Gujarat", "27": "Maharashtra", "09": "Uttar Pradesh", "06": "Haryana"}
PRICE_PCTS = [4, 7, 9, 14, 20]       # -> 3 review, 2 reject
QTY_EXCESS = [5, 8, 25, 40, 60]      # -> 2 review, 3 reject
KINDS = ["clean"] * 35 + ["price"] * 5 + ["gst"] * 4 + ["unknown"] * 4 + ["qty"] * 5 + ["typo"] * 3  # + 4 duplicates = 60


def make_vendor(rng, fake, idx, name, category, prefix="V"):
    sc = rng.choice(STATE_POOL)
    pan = "".join(rng.choices(string.ascii_uppercase, k=3)) + "C" + name[0].upper() + f"{rng.randint(1000, 9999)}" + rng.choice(string.ascii_uppercase)
    addr = fake.street_address().replace("\n", ", ") + ", " + fake.city()
    return {"vendor_id": f"{prefix}{idx:03d}", "name": name, "gstin": make_gstin(sc, pan), "state_code": sc,
            "state": STATES[sc], "address": addr, "category": category, "gst_rate": C.CATALOG[category]["rate"],
            "template": "ABC"[idx % 3]}


def typo_name(rng, name):
    """Introduce a typo that lands in the 'likely typo' similarity band (86-94.5)."""
    for _ in range(500):
        s = list(name)
        for _ in range(rng.randint(2, 3)):
            i = rng.randrange(1, len(s) - 2)
            if not (s[i].isalpha() and s[i + 1].isalpha()):
                continue
            op = rng.choice(["swap", "drop", "double"])
            if op == "swap":
                s[i], s[i + 1] = s[i + 1], s[i]
            elif op == "drop":
                del s[i]
            else:
                s.insert(i, s[i])
        new = "".join(s)
        if 86 <= name_score(new, name) <= 94.5:
            return new
    raise RuntimeError("could not build a typo in range for " + name)


def fields_for(v, printed_name, inv_no, inv_date, po_no, lines, rate):
    inter = v["state_code"] != C.BUYER["state_code"]
    items = [{**l, "amount": round(l["qty"] * l["unit_price"], 2)} for l in lines]
    sub = round(sum(i["amount"] for i in items), 2)
    if inter:
        tax = round(sub * rate / 100, 2)
    else:
        tax = round(2 * round(sub * rate / 200, 2), 2)
    return {"invoice_no": inv_no, "invoice_date": inv_date.isoformat(), "vendor_name": printed_name,
            "vendor_gstin": v["gstin"], "po_number": po_no,
            "line_items": [{k: i[k] for k in ("description", "hsn", "qty", "unit_price", "amount")} for i in items],
            "subtotal": sub, "tax_type": "IGST" if inter else "CGST_SGST", "gst_rate": float(rate),
            "tax_amount": tax, "total": round(sub + tax, 2)}


def new_inv_no(rng, v, used):
    while True:
        n = {"A": lambda: f"INV/25-26/{rng.randint(100, 999)}", "B": lambda: f"TI-{rng.randint(10000, 99999)}",
             "C": lambda: f"C-2025-{rng.randint(1000, 9999)}"}[v["template"]]()
        if n not in used:
            used.add(n)
            return n


def build_dataset(seed=SEED):
    rng = random.Random(seed)
    Faker.seed(seed)
    fake = Faker("en_IN")
    vendors = [make_vendor(rng, fake, i + 1, n, c) for i, (n, c) in enumerate(zip(VENDOR_NAMES, CATEGORIES))]
    unknown = [make_vendor(rng, fake, i + 1, n, rng.choice(list(C.CATALOG)), prefix="X") for i, n in enumerate(UNKNOWN_NAMES)]
    kinds = KINDS[:]
    rng.shuffle(kinds)
    price_pcts, qty_ex = PRICE_PCTS[:], QTY_EXCESS[:]
    rng.shuffle(price_pcts), rng.shuffle(qty_ex)
    used_nos, pos, grns, cases, po_seq = set(), [], [], [], 0

    for kind in kinds:
        v = unknown.pop() if kind == "unknown" else rng.choice(vendors)
        picks = rng.sample(C.CATALOG[v["category"]]["items"], rng.randint(2, 4))
        po_lines = [{"description": d, "hsn": h, "qty": rng.randrange(20, 121, 5), "unit_price": round(rng.uniform(lo, hi), 2)}
                    for d, h, lo, hi in picks]
        po_date = date(2025, 4, 1) + timedelta(days=rng.randint(0, 200))
        grn_date = po_date + timedelta(days=rng.randint(3, 10))
        inv_date = grn_date + timedelta(days=rng.randint(1, 6))
        inv_lines = [dict(l) for l in po_lines]
        grn_lines = [{"description": l["description"], "qty": l["qty"]} for l in po_lines]
        rate, name, expected, detail = v["gst_rate"], v["name"], "auto_approve", ""

        if kind == "unknown":
            po_no = f"PO-25-{rng.randint(9000, 9999)}"          # not in our PO book
            expected, detail = "reject", f"Vendor '{name}' is not in the vendor master"
        else:
            po_seq += 1
            po_no = f"PO-25-{po_seq:04d}"
            pos.append({"po_number": po_no, "vendor_id": v["vendor_id"], "po_date": po_date.isoformat(), "lines": po_lines})
            grns.append({"grn_number": f"GRN-25-{po_seq:04d}", "po_number": po_no, "grn_date": grn_date.isoformat(), "lines": grn_lines})
        if kind == "price":
            i = rng.randrange(len(inv_lines))
            inv_lines[i]["unit_price"] = round(po_lines[i]["unit_price"] * (1 + price_pcts.pop() / 100), 2)
            pct = (inv_lines[i]["unit_price"] - po_lines[i]["unit_price"]) / po_lines[i]["unit_price"] * 100
            expected = "needs_review" if pct <= C.PRICE_REVIEW_PCT else "reject"
            detail = f"{inv_lines[i]['description']}: invoiced {inv_lines[i]['unit_price']} vs PO {po_lines[i]['unit_price']} ({pct:+.1f}%)"
        elif kind == "qty":
            i = rng.randrange(len(inv_lines))
            recv = max(1, round(inv_lines[i]["qty"] / (1 + qty_ex.pop() / 100)))
            grn_lines[i]["qty"] = recv
            pct = (inv_lines[i]["qty"] - recv) / recv * 100
            expected = "needs_review" if pct <= C.QTY_REVIEW_PCT else "reject"
            detail = f"{inv_lines[i]['description']}: invoiced {inv_lines[i]['qty']} vs received {recv} ({pct:+.1f}%)"
        elif kind == "gst":
            rate = rng.choice([r for r in (5, 12, 18, 28) if r != rate])
            expected, detail = "reject", f"GST charged at {rate}% instead of {v['gst_rate']}%"
        elif kind == "typo":
            name = typo_name(rng, v["name"])
            expected, detail = "needs_review", f"Vendor name printed as '{name}' (master: '{v['name']}')"
        f = fields_for(v, name, new_inv_no(rng, v, used_nos), inv_date, po_no, inv_lines, rate)
        cases.append({"kind": kind, "vendor": v, "fields": f, "expected": expected, "detail": detail, "inv_date": inv_date})

    # 4 duplicates of clean invoices: 2 exact re-sends (reject), 2 same-amount-new-number (review)
    originals = rng.sample([c for c in cases if c["kind"] == "clean"], 4)
    order = cases[:]
    for n, orig in enumerate(originals):
        f = json.loads(json.dumps(orig["fields"]))
        d = orig["inv_date"]
        if n < 2:
            expected, detail = "reject", f"Exact duplicate of invoice {f['invoice_no']}"
        else:
            f["invoice_no"] = new_inv_no(rng, orig["vendor"], used_nos)
            d = d + timedelta(days=rng.randint(2, 5))
            f["invoice_date"] = d.isoformat()
            expected, detail = "needs_review", f"Same vendor and amount as {orig['fields']['invoice_no']}, new invoice number"
        dup = {"kind": "duplicate", "vendor": orig["vendor"], "fields": f, "expected": expected, "detail": detail, "inv_date": d, "dup_of": orig}
        order.insert(rng.randint(order.index(orig) + 1, len(order)), dup)

    scanned = set(rng.sample(range(len(order)), N_SCANNED))
    truth = []
    for i, c in enumerate(order):
        inv_id = f"INV-{i + 1:04d}"
        c["id"] = inv_id
        truth.append({"invoice_id": inv_id, "file": f"{inv_id}.pdf", "fields": c["fields"], "is_scanned": i in scanned,
                      "planted_issue": None if c["kind"] == "clean" else c["kind"], "issue_detail": c["detail"],
                      "expected_status": c["expected"], "template": c["vendor"]["template"],
                      "duplicate_of": c["dup_of"]["id"] if "dup_of" in c else None})
    return vendors, pos, grns, order, truth


# ----------------------------------------------------------------- PDF rendering
def _date_str(tpl, iso):
    d = date.fromisoformat(iso)
    return {"A": d.strftime("%d/%m/%Y"), "B": d.strftime("%d-%b-%Y"), "C": f"{d.day} {d.strftime('%B %Y')}"}[tpl]


def _totals(c, f, y, label_x, val_x, rs, sub_lbl, tot_lbl, style):
    c.setFont("Helvetica", 10)
    c.drawString(label_x, y, sub_lbl); c.drawRightString(val_x, y, rs + inr(f["subtotal"])); y -= 16
    r = f["gst_rate"]
    rs_ = (f"{r:g}" if f["tax_type"] == "IGST" else f"{r / 2:g}")
    if f["tax_type"] == "IGST":
        parts = [("IGST", r, f["tax_amount"])]
    else:
        half = round(f["tax_amount"] / 2, 2)
        parts = [("CGST", r / 2, half), ("SGST", r / 2, half)]
    for name, rate, amt in parts:
        lbl = f"{name} @ {rate:g}%:" if style == "A" else f"{name} ({rate:g}%)"
        c.drawString(label_x, y, lbl); c.drawRightString(val_x, y, rs + inr(amt)); y -= 16
    c.setFont("Helvetica-Bold", 11)
    c.drawString(label_x, y - 4, tot_lbl); c.drawRightString(val_x, y - 4, rs + inr(f["total"]))


def render_pdf(path, f, v):
    tpl, W, H = v["template"], *A4
    c = canvas.Canvas(str(path), pagesize=A4)
    ds, buyer = _date_str(tpl, f["invoice_date"]), C.BUYER
    items = f["line_items"]
    if tpl == "A":
        c.setFont("Helvetica-Bold", 13); c.drawCentredString(W / 2, H - 35, "TAX INVOICE")
        c.setFont("Helvetica-Bold", 15); c.drawString(40, H - 60, f["vendor_name"])
        c.setFont("Helvetica", 9); c.drawString(40, H - 74, v["address"]); c.drawString(40, H - 87, f"GSTIN: {f['vendor_gstin']}")
        c.setFont("Helvetica", 10)
        c.drawString(40, H - 115, f"Invoice No: {f['invoice_no']}"); c.drawString(330, H - 115, f"Date: {ds}")
        c.drawString(40, H - 130, f"PO Ref: {f['po_number']}")
        c.drawString(40, H - 155, "Bill To:"); c.drawString(40, H - 168, buyer["name"])
        c.drawString(40, H - 181, buyer["address"]); c.drawString(40, H - 194, f"GSTIN: {buyer['gstin']}")
        y = H - 225
        c.setFont("Helvetica-Bold", 9)
        for x, t, right in [(40, "#", 0), (60, "Description", 0), (250, "HSN", 0), (320, "Qty", 1), (420, "Rate", 1), (555, "Amount", 1)]:
            (c.drawRightString if right else c.drawString)(x, y, t)
        c.line(40, y - 4, 555, y - 4); y -= 20; c.setFont("Helvetica", 9)
        for n, it in enumerate(items, 1):
            c.drawString(40, y, str(n)); c.drawString(60, y, it["description"]); c.drawString(250, y, it["hsn"])
            c.drawRightString(320, y, str(it["qty"])); c.drawRightString(420, y, inr(it["unit_price"])); c.drawRightString(555, y, inr(it["amount"]))
            y -= 16
        _totals(c, f, y - 14, 380, 555, "", "Subtotal", "Total:", "A")
    elif tpl == "B":
        c.setFont("Helvetica-Bold", 14); c.drawString(40, H - 45, "Tax Invoice (Original for Recipient)")
        c.setFont("Helvetica", 10)
        c.drawString(40, H - 75, f"Tax Invoice No. : {f['invoice_no']}"); c.drawString(330, H - 75, f"Dated : {ds}")
        c.drawString(40, H - 92, f"Supplier : {f['vendor_name']}")
        c.drawString(40, H - 106, f"Supplier GSTIN : {f['vendor_gstin']}")
        c.drawString(40, H - 120, v["address"])
        c.drawString(40, H - 142, f"Against PO : {f['po_number']}")
        c.drawString(40, H - 165, f"Buyer : {buyer['name']}"); c.drawString(40, H - 179, f"Buyer GSTIN : {buyer['gstin']}")
        y = H - 210
        c.setFont("Helvetica-Bold", 9)
        for x, t, right in [(40, "Sl", 0), (60, "Particulars", 0), (250, "HSN/SAC", 0), (360, "Rate", 1), (410, "Qty", 1), (555, "Amount", 1)]:
            (c.drawRightString if right else c.drawString)(x, y, t)
        c.rect(36, y - 6, 523, 18, stroke=1, fill=0); y -= 22; c.setFont("Helvetica", 9)
        for n, it in enumerate(items, 1):
            c.drawString(40, y, str(n)); c.drawString(60, y, it["description"]); c.drawString(250, y, it["hsn"])
            c.drawRightString(360, y, inr(it["unit_price"])); c.drawRightString(410, y, str(it["qty"])); c.drawRightString(555, y, inr(it["amount"]))
            y -= 16
        _totals(c, f, y - 14, 380, 555, "Rs. ", "Taxable Value", "Total Payable", "B")
    else:
        c.setFont("Helvetica-Bold", 16); c.drawString(40, H - 50, f"INVOICE #{f['invoice_no']}")
        c.setFont("Helvetica", 10)
        c.drawString(40, H - 80, f"From: {f['vendor_name']}"); c.drawString(40, H - 94, f"GST No: {f['vendor_gstin']}")
        c.drawString(40, H - 108, v["address"])
        c.drawString(40, H - 130, f"Invoice Date: {ds}"); c.drawString(40, H - 144, f"Customer PO: {f['po_number']}")
        c.drawString(40, H - 168, f"To: {buyer['name']}"); c.drawString(40, H - 182, f"Buyer GST No: {buyer['gstin']}")
        y = H - 215
        c.setFont("Helvetica-Bold", 9); c.drawString(40, y, "Item (HSN)"); c.drawString(380, y, "Qty x Rate = Amount"); c.line(40, y - 4, 555, y - 4)
        y -= 20; c.setFont("Helvetica", 9)
        for it in items:
            c.drawString(40, y, f"{it['description']} (HSN {it['hsn']})")
            c.drawString(330, y, f"{it['qty']} x {inr(it['unit_price'])} = {inr(it['amount'])}")
            y -= 16
        _totals(c, f, y - 14, 380, 555, "Rs. ", "Sub Total", "Grand Total", "C")
    c.showPage(); c.save()


def make_scanned(path, rng_seed):
    """Rasterise the PDF and degrade it: slight rotation, blur, grey tint, noise. Result has no text layer."""
    with pdfplumber.open(path) as pdf:
        img = pdf.pages[0].to_image(resolution=135).original.convert("L")
    r = np.random.default_rng(rng_seed)
    img = img.rotate(float(r.uniform(-1.0, 1.0)), expand=True, fillcolor=255, resample=Image.BICUBIC)
    img = img.filter(ImageFilter.GaussianBlur(float(r.uniform(0.6, 1.0))))
    arr = np.asarray(img).astype(float) * 0.93 + 10
    arr += r.normal(0, 10, arr.shape)
    Image.fromarray(np.clip(arr, 0, 255).astype("uint8")).convert("RGB").save(path, "PDF", resolution=135)


def main(seed=SEED):
    vendors, pos, grns, order, truth = build_dataset(seed)
    for p in C.INVOICES.glob("*.pdf"):
        p.unlink(missing_ok=True)
    for case, t in zip(order, truth):
        path = C.INVOICES / t["file"]
        render_pdf(path, case["fields"], case["vendor"])
        if t["is_scanned"]:
            make_scanned(path, seed + int(t["invoice_id"][4:]))
    json.dump([{k: v for k, v in x.items() if k != "template"} for x in vendors], open(C.DATA / "vendors.json", "w"), indent=2)
    json.dump(pos, open(C.DATA / "pos.json", "w"), indent=2)
    json.dump(grns, open(C.DATA / "grns.json", "w"), indent=2)
    json.dump(truth, open(C.GROUND_TRUTH, "w"), indent=2)
    if C.DB_PATH.exists():
        C.DB_PATH.unlink(missing_ok=True)
    db.seed_masters(vendors, pos, grns)
    planted = sum(1 for t in truth if t["planted_issue"])
    print(f"Generated {len(vendors)} vendors, {len(pos)} POs, {len(grns)} GRNs, {len(truth)} invoices "
          f"({sum(t['is_scanned'] for t in truth)} scanned, {planted} planted problems) in {C.DATA}")


if __name__ == "__main__":
    main()
