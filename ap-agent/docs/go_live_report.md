# Go-live report: AP Agent for Sharma Distributors (pilot, synthetic data)

**Verdict:** NOT ready: targets in docs/scope.md are not all met yet (human review stays in the loop).
LLM used for these numbers: NO - run build_demo.py with API keys for LLM-path numbers.

## Results on 60 synthetic invoices (15 scanned, 25 planted problems)
| Metric | Target | Regex only | Regex + learned rules |
|---|---|---|---|
| Field accuracy | >= 95% | 97.9% | 97.9% |
| Planted problems flagged | >= 90% | 25/25 | 25/25 |
| False-flag rate | <= 10% | 22.9% | 22.9% |
| Invoices needing LLM | <= 20% | 0.0% | 0.0% |
| Cost per invoice | < Rs. 1 | $0.0 | $0.0 (paid-equivalent $0.0) |

## What auto-approves vs goes to a person
Auto-approved: 27 | Needs review: 20 | Rejected: 13 (of 60).

## Known failures
- Missed planted problems (auto-approved): []
- Clean invoices falsely flagged: 8 of 35 [{"invoice": "INV-0011", "why": "Needs review: [Extraction] Could not fully validate extraction: sum of lines != subtotal"}, {"invoice": "INV-0013", "why": "Needs review: [Extraction] Could not fully validate extraction: sum of lines != subtotal"}, {"invoice": "INV-0017", "why": "Needs review: [Extraction] Could not fully validate extraction: sum of lines != subtotal"}, {"invoice": "INV-0018", "why": "Needs review: [Extraction] Could not fully validate extraction: sum of lines != subtotal"}, {"invoice": "INV-0021", "why": "Needs review: [Extraction] Could not fully validate extraction: sum of 
- Scanned invoices: OCR drops spaces and swaps characters; validation (GSTIN checksum, line math) catches most, not all.

## Before real go-live
Real invoice samples (only 3 layouts tested), Tally/ERP integration, auth and audit log, e-invoice IRN check, 2-4 weeks of shadow mode next to the manual process.
