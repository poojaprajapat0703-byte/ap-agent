"""Precompute everything the deployed demo shows (run this locally WITH your API keys, then commit data/ and cache/):
    python build_demo.py
Writes data/demo_results.json (loaded by the 'Run demo' button), data/eval_results.json, baseline.md, docs/go_live_report.md."""
import json
import config as C
import evals
import llm_extract
import service

service.ensure_data()
llm = llm_extract.is_available()
service.process_all(use_llm=llm)
service.save_demo_snapshot()
ev = evals.run_all(no_llm=not llm)
h, base = ev["headline"], ev["configs"][0]
rows = service.metrics()
report = f"""# Go-live report: AP Agent for Sharma Distributors (pilot, synthetic data)

**Verdict:** {'Ready for a supervised pilot' if h['false_flag_rate'] <= 10 and h['planted_flagged'] >= 0.9 * h['planted_total'] else 'NOT ready: targets in docs/scope.md are not all met yet'} (human review stays in the loop).
LLM used for these numbers: {'yes (' + C.PRIMARY_MODEL + ')' if llm else 'NO - run build_demo.py with API keys for LLM-path numbers'}.

## Results on 60 synthetic invoices (15 scanned, 25 planted problems)
| Metric | Target | Regex only | {h['name']} |
|---|---|---|---|
| Field accuracy | >= 95% | {base['overall_field_accuracy']}% | {h['overall_field_accuracy']}% |
| Planted problems flagged | >= 90% | {base['planted_flagged']}/{base['planted_total']} | {h['planted_flagged']}/{h['planted_total']} |
| False-flag rate | <= 10% | {base['false_flag_rate']}% | {h['false_flag_rate']}% |
| Invoices needing LLM | <= 20% | {base['pct_needing_llm']}% | {h['pct_needing_llm']}% |
| Cost per invoice | < Rs. 1 | ${base['cost_per_invoice_usd']} | ${h['cost_per_invoice_usd']} (paid-equivalent ${h['paid_equiv_per_invoice_usd']}) |

## What auto-approves vs goes to a person
Auto-approved: {rows['auto_approve']} | Needs review: {rows['needs_review']} | Rejected: {rows['reject']} (of {rows['processed']}).

## Known failures
- Missed planted problems (auto-approved): {json.dumps(h['missed']) or 'none'}
- Clean invoices falsely flagged: {h['false_flags']} of {h['clean_total']} {json.dumps(h['false_flag_list'])[:600]}
- Scanned invoices: OCR drops spaces and swaps characters; validation (GSTIN checksum, line math) catches most, not all.

## Before real go-live
Real invoice samples (only 3 layouts tested), Tally/ERP integration, auth and audit log, e-invoice IRN check, 2-4 weeks of shadow mode next to the manual process.
"""
(C.ROOT / "docs" / "go_live_report.md").write_text(report)
print(report)
