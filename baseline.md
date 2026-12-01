# Eval baseline

| Metric | Regex only | Regex + LLM | Regex + LLM + learned rules |
|---|---|---|---|
| Field accuracy (all fields) | 95.9% | 99.1% | 99.1% |
| Record accuracy (every field right) | 81.7% | 90.0% | 90.0% |
|   - digital PDFs | 100.0% | 100.0% | 100.0% |
|   - scanned PDFs | 26.7% | 60.0% | 60.0% |
| Invoices needing the LLM | 0.0% | 16.7% | 16.7% |
| LLM API calls (uncached) | 0 | 0 | 0 |
| Planted problems flagged | 25/25 | 24/25 | 24/25 |
| Planted problems given the right status | 24/25 | 23/25 | 23/25 |
| False-flag rate (clean invoices flagged) | 22.9% | 2.9% | 2.9% |
| Status accuracy (all 60) | 85.0% | 95.0% | 95.0% |
| LLM cost per invoice (actual, USD) | 0.0 | 0.0 | 0.0 |
| LLM cost per invoice (paid-equivalent, USD) | 0.0 | 0.000431 | 0.000431 |

Notes:
- 'Flagged' = not auto-approved. Some flags are only because extraction failed validation, so they are credited separately in eval_results.json.
- Vendor-typo invoices are expected to need review; once a reviewer fixes one, the learned rule auto-fixes repeats, so that column can show them passing.
