# Go-live report: AP Agent for Sharma Distributors (pilot, synthetic data)

**Verdict:** Ready for a supervised pilot (human review stays in the loop).
LLM used for these numbers: yes (groq/openai/gpt-oss-120b).

## Results on 60 synthetic invoices (15 scanned, 25 planted problems)
| Metric | Target | Regex only | Regex + LLM + learned rules |
|---|---|---|---|
| Field accuracy | >= 95% | 95.9% | 99.1% |
| Planted problems flagged | >= 90% | 25/25 | 24/25 |
| False-flag rate | <= 10% | 22.9% | 2.9% |
| Invoices needing LLM | <= 20% | 0.0% | 16.7% |
| Cost per invoice | < Rs. 1 | $0.0 | $0.0 (paid-equivalent $0.000431) |

## What auto-approves vs goes to a person
Auto-approved: 35 | Needs review: 11 | Rejected: 14 (of 60).

## Known failures
- Missed planted problems (auto-approved): [{"invoice": "INV-0009", "issue": "typo", "detail": "Vendor name printed as 'Gutpa Agro Foods Pvt td' (master: 'Gupta Agro Foods Pvt Ltd')"}]
- Clean invoices falsely flagged: 1 of 35 [{"invoice": "INV-0018", "why": "Needs review: [Quantity] 'Toor Dal' has no goods receipt line; 'Tea Leaves' has no goods receipt line; 'Sugar' has no goods receipt line; 'Basmati Rice' has no goods receipt line"}]
- Scanned invoices: OCR drops spaces and swaps characters; validation (GSTIN checksum, line math) catches most, not all.

## Before real go-live
Real invoice samples (only 3 layouts tested), Tally/ERP integration, auth and audit log, e-invoice IRN check, 2-4 weeks of shadow mode next to the manual process.
