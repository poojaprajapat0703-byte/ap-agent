# Scope: AP Automation for Sharma Distributors

**Client:** Sharma Distributors, an FMCG/electronics distributor in Jaipur (GSTIN 08AAFCS4521K1Z8), ~15 active vendors in this pilot.
**Today:** two accounts staff key ~300 invoices/month by hand, check against POs in Excel (~8 min/invoice), and approve by email.
**Pain points:** duplicate payments, price differences vs PO missed, wrong GST rates, vendor-name inconsistencies, scanned invoices from small vendors.

## Success metrics
| Metric | Target |
|---|---|
| Field extraction accuracy | >= 95% |
| Planted bad invoices caught | >= 90% |
| False-flag rate on clean invoices | <= 10% |
| Invoices needing an LLM | <= 20% |
| LLM cost per invoice | < Rs. 1 |

## In scope
Extraction (digital + scanned), 3-way match (invoice / PO / goods receipt), GST and duplicate checks, review queue with corrections, CSV/Sheets export, MCP tools.
## Out of scope
Payments, Tally/ERP integration, multi-currency, e-invoice IRN validation, authentication.
## Data
Fully synthetic (Faker + reportlab): 15 vendors, 60 invoices (15 scanned), 25 planted problems, ground truth in `data/ground_truth.json`.
