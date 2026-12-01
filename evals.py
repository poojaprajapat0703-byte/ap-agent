"""Evaluation harness. Runs the pipeline + matcher over all 60 invoices and compares with ground_truth.json.

    python evals.py            # regex-only, regex+LLM (if API keys set), and +learned rules
    python evals.py --no-llm   # never call an LLM

Outputs: data/eval_results.json (used by the dashboard) and baseline.md (before/after table).
"""
import argparse
import json
import config as C
import db
import feedback
import llm_extract
import matcher
import pipeline
import service

FIELDS = ["invoice_no", "invoice_date", "vendor_name", "vendor_gstin", "po_number", "line_items",
          "subtotal", "tax_type", "gst_rate", "tax_amount", "total"]


def _items(lst):
    return [(i["description"], i["hsn"], int(i["qty"]), round(float(i["unit_price"]), 2), round(float(i["amount"]), 2)) for i in (lst or [])]


def field_ok(f, got, want):
    if f == "line_items":
        return _items(got) == _items(want)
    if isinstance(want, float):
        return got is not None and abs(float(got) - want) < 0.01
    return got == want


def run_config(name, truth, use_llm, use_learned, masters, with_regression=False):
    vendor_names = [v["name"] for v in masters["vendors"]]
    seen, rows = [], []
    for t in truth:
        ext = pipeline.extract(C.INVOICES / t["file"], use_llm=use_llm, use_learned=use_learned, vendor_names=vendor_names)
        m = matcher.match(ext, masters, seen)
        inv = ext["invoice"]
        if inv.get("invoice_no"):
            seen.append({"file": t["file"], "vendor_gstin": inv.get("vendor_gstin"), "invoice_no": inv["invoice_no"], "total": inv.get("total")})
        rows.append((t, ext, m, {f: field_ok(f, inv.get(f), t["fields"][f]) for f in FIELDS}))

    n = len(rows)
    planted = [r for r in rows if r[0]["planted_issue"]]
    clean = [r for r in rows if not r[0]["planted_issue"]]
    flagged = [r for r in planted if r[2]["status"] != "auto_approve"]
    false_flags = [r for r in clean if r[2]["status"] != "auto_approve"]
    llm_rows = [r for r in rows if r[1]["used_llm"] and r[1]["llm_meta"]]
    toks_in = sum(r[1]["llm_meta"]["prompt_tokens"] for r in llm_rows)
    toks_out = sum(r[1]["llm_meta"]["completion_tokens"] for r in llm_rows)
    pct = lambda a, b: round(100 * a / b, 1) if b else 0.0
    digital = [r for r in rows if not r[0]["is_scanned"]]
    scanned = [r for r in rows if r[0]["is_scanned"]]
    res = {
        "name": name, "use_llm": use_llm, "use_learned": use_learned, "n": n,
        "field_accuracy": {f: pct(sum(r[3][f] for r in rows), n) for f in FIELDS},
        "overall_field_accuracy": pct(sum(sum(r[3].values()) for r in rows), n * len(FIELDS)),
        "record_accuracy": pct(sum(all(r[3].values()) for r in rows), n),
        "record_accuracy_digital": pct(sum(all(r[3].values()) for r in digital), len(digital)),
        "record_accuracy_scanned": pct(sum(all(r[3].values()) for r in scanned), len(scanned)),
        "pct_needing_llm": pct(sum(r[1]["used_llm"] for r in rows), n),
        "llm_invoices": sum(r[1]["used_llm"] for r in rows),
        "llm_api_calls": sum(1 for r in llm_rows if not r[1]["llm_meta"]["cache_hit"]),
        "llm_cache_hits": sum(1 for r in llm_rows if r[1]["llm_meta"]["cache_hit"]),
        "llm_errors": sorted({r[1]["llm_error"] for r in rows if r[1]["llm_error"]}),
        "status_accuracy": pct(sum(r[2]["status"] == r[0]["expected_status"] for r in rows), n),
        "planted_total": len(planted), "planted_flagged": len(flagged),
        "planted_correct_status": sum(r[2]["status"] == r[0]["expected_status"] for r in planted),
        "flagged_only_because_extraction_failed": sum(1 for r in flagged if r[2]["checks"][0]["name"] == "Extraction"),
        "clean_total": len(clean), "false_flags": len(false_flags), "false_flag_rate": pct(len(false_flags), len(clean)),
        "cost_usd": round(sum(r[1]["llm_meta"]["cost"] for r in llm_rows), 5),
        "paid_equiv_usd": round(toks_in / 1e6 * C.PAID_EQUIV_IN_PER_M + toks_out / 1e6 * C.PAID_EQUIV_OUT_PER_M, 5),
        "tokens_in": toks_in, "tokens_out": toks_out,
        "missed": [{"invoice": r[0]["invoice_id"], "issue": r[0]["planted_issue"], "detail": r[0]["issue_detail"]} for r in planted if r[2]["status"] == "auto_approve"],
        "false_flag_list": [{"invoice": r[0]["invoice_id"], "why": r[2]["explanation"][:200]} for r in false_flags],
    }
    res["cost_per_invoice_usd"] = round(res["cost_usd"] / n, 6)
    res["paid_equiv_per_invoice_usd"] = round(res["paid_equiv_usd"] / n, 6)
    if with_regression:
        total = ok = 0   # one check per corrected field
        for c in feedback.load_cases():
            e = pipeline.extract(C.INVOICES / c["invoice_file"], use_llm=use_llm, use_learned=use_learned, vendor_names=vendor_names)
            for f, ch in c["corrections"].items():
                total += 1
                ok += field_ok(f, e["invoice"].get(f), ch["right"])
        res["regression_cases"], res["regression_passing"] = total, ok
    return res


def write_baseline(results):
    cols = [(r["name"]) for r in results]
    rows = [("Field accuracy (all fields)", "overall_field_accuracy", "%"), ("Record accuracy (every field right)", "record_accuracy", "%"),
            ("  - digital PDFs", "record_accuracy_digital", "%"), ("  - scanned PDFs", "record_accuracy_scanned", "%"),
            ("Invoices needing the LLM", "pct_needing_llm", "%"), ("LLM API calls (uncached)", "llm_api_calls", ""),
            ("Planted problems flagged", "planted_flagged", f"/{results[0]['planted_total']}"),
            ("Planted problems given the right status", "planted_correct_status", f"/{results[0]['planted_total']}"),
            ("False-flag rate (clean invoices flagged)", "false_flag_rate", "%"), ("Status accuracy (all 60)", "status_accuracy", "%"),
            ("LLM cost per invoice (actual, USD)", "cost_per_invoice_usd", ""), ("LLM cost per invoice (paid-equivalent, USD)", "paid_equiv_per_invoice_usd", "")]
    out = ["# Eval baseline", "", "| Metric | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for label, key, unit in rows:
        out.append(f"| {label} | " + " | ".join(f"{r[key]}{unit}" for r in results) + " |")
    out += ["", "Notes:", "- 'Flagged' = not auto-approved. Some flags are only because extraction failed validation, so they are credited separately in eval_results.json.",
            "- Vendor-typo invoices are expected to need review; once a reviewer fixes one, the learned rule auto-fixes repeats, so that column can show them passing."]
    C.BASELINE_MD.write_text("\n".join(out) + "\n")


def run_all(no_llm=False):
    service.ensure_data()
    truth = json.load(open(C.GROUND_TRUTH))
    masters = db.load_masters()
    llm_ok = llm_extract.is_available() and not no_llm
    results = [run_config("Regex only", truth, False, False, masters)]
    if llm_ok:
        results.append(run_config("Regex + LLM", truth, True, False, masters))
    results.append(run_config("Regex + LLM + learned rules" if llm_ok else "Regex + learned rules", truth, llm_ok, True, masters, with_regression=True))
    out = {"configs": results, "headline": results[-1], "llm_available": llm_ok}
    json.dump(out, open(C.EVAL_RESULTS, "w"), indent=2)
    write_baseline(results)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true")
    out = run_all(ap.parse_args().no_llm)
    results = out["configs"]
    print(open(C.BASELINE_MD).read())
    last = results[-1]
    if last.get("regression_cases") is not None:
        print(f"Regression suite (from reviewer corrections): {last['regression_passing']}/{last['regression_cases']} passing")
    if not out["llm_available"]:
        print("NOTE: no LLM configured (set GEMINI_API_KEY / GROQ_API_KEY) - invoices that fail validation went to review instead.")
    for r in results:
        if r["llm_errors"]:
            print(f"[{r['name']}] LLM issues:", r["llm_errors"])
    print("Planted problems missed (auto-approved):", last["missed"])


if __name__ == "__main__":
    main()
