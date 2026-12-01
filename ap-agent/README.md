# AP Agent: invoice automation for "Sharma Distributors"

Reads vendor invoices (digital + scanned PDFs), extracts fields **regex-first** (free), calls an **LLM only when validation fails**
(cached), runs **3-way matching** (invoice / PO / goods receipt) and routes each invoice to auto-approve, needs-review or reject.
Reviewer corrections become regression test cases and learned rules. Exposed as a Streamlit app and an MCP server.

Live demo: _add link_  |  Demo video: _add Loom link_

```
PDF -> pdfplumber / RapidOCR -> regex parser -> validate (GSTIN checksum, line math, totals)
   |- valid   -> done (no LLM, zero cost)
   |_ invalid -> LLM via LiteLLM (Gemini Flash -> Groq fallback, disk cache)
-> 3-way match + vendor/duplicate/GST/arithmetic rules -> template explanation
-> review queue -> corrections => test_cases.json + learned_rules.json
-> CSV / Google Sheets export + MCP tools
```

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env   # add GEMINI_API_KEY and/or GROQ_API_KEY (free tiers); then export them or use your shell's dotenv
python generate_data.py          # 60 invoice PDFs + master data + ground_truth.json (deterministic, seed 42)
python evals.py                  # accuracy, planted problems caught, false flags, LLM %, cost -> baseline.md
streamlit run streamlit_app.py   # Upload / Review queue / Dashboard
python mcp_server.py             # MCP server (stdio)
pytest -q                        # tests (LLM path tested with a fake router)
```
Without API keys everything still runs; invoices that fail validation simply go to the review queue.

## Dataset (all synthetic)
15 vendors, 52 POs, 52 goods receipts, 60 invoices in 3 layouts, 15 of them rasterised/blurred/noised to look scanned.
25 planted problems: 4 duplicates, 5 price mismatches, 4 wrong GST rates, 4 unknown vendors, 5 quantity mismatches, 3 vendor-name typos.
(Counts differ from the original plan - 25 POs / 20 receipts - so that every invoice has a PO and receipt to match against.)

## Match rules (thresholds in `config.py`)
| Check | Pass | Review | Reject |
|---|---|---|---|
| Vendor | name >= 95% similar | 85-95% (typo) | not in master |
| Duplicate | none | same vendor + amount, new number | same vendor + invoice no. |
| Unit price vs PO | within 2% | 2-10% | > 10% |
| Quantity vs receipt | <= received | up to +10% | > +10% or no receipt |
| GST | matches HSN rate | unknown HSN / wrong tax type | wrong rate |
| Totals | tie out | gap <= 5 | larger gap |

## Results
Run `python evals.py` and paste your numbers from `baseline.md` here. Numbers measured without an LLM key in development:
digital PDFs 100% record accuracy; scanned 20% (the rest need the LLM); all 25 planted problems flagged. **LLM-path numbers are not
included until you run with real keys.**

## Honest limitations
- Data is synthetic; real invoices are messier. Only 3 layouts are supported by the regex parser (others fall to the LLM).
- Two small OCR heuristics (snap descriptions to the item master, l/I fix in invoice-number prefixes) were added after inspecting errors.
- "Planted problems caught" counts any non-auto-approve status; see `eval_results.json` for how many were flagged only because extraction failed.
- Learned vendor-name rules normalise a typo to the master name, so they reduce review-queue load rather than raising extraction accuracy vs the printed text.
- Not covered: payments, Tally/ERP, e-invoice IRN, auth.

## Deploy (Streamlit Community Cloud)
Push to GitHub (commit `data/` and `cache/` so the demo works without keys), set main file `streamlit_app.py`, add keys under Secrets (optional).
`packages.txt` installs the system libs RapidOCR needs.

## Claude Desktop MCP config
```json
{"mcpServers": {"ap-agent": {"command": "/path/to/.venv/bin/python", "args": ["/path/to/ap-agent/mcp_server.py"]}}}
```
