# Eval baseline

| Metric | Regex only | Regex + learned rules |
|---|---|---|
| Field accuracy (all fields) | 97.9% | 97.9% |
| Record accuracy (every field right) | 80.0% | 80.0% |
|   - digital PDFs | 100.0% | 100.0% |
|   - scanned PDFs | 20.0% | 20.0% |
| Invoices needing the LLM | 0.0% | 0.0% |
| LLM API calls (uncached) | 0 | 0 |
| Planted problems flagged | 25/25 | 25/25 |
| Planted problems given the right status | 23/25 | 23/25 |
| False-flag rate (clean invoices flagged) | 22.9% | 22.9% |
| Status accuracy (all 60) | 83.3% | 83.3% |
| LLM cost per invoice (actual, USD) | 0.0 | 0.0 |
| LLM cost per invoice (paid-equivalent, USD) | 0.0 | 0.0 |

Notes:
- 'Flagged' = not auto-approved. Some flags are only because extraction failed validation, so they are credited separately in eval_results.json.
- Vendor-typo invoices are expected to need review; once a reviewer fixes one, the learned rule auto-fixes repeats, so that column can show them passing.
