# AP Invoice Agent

**Invoice extraction, 3-way matching and a ground-truth eval harness for accounts payable.**
Built for a fictional client, *Sharma Distributors*, on fully synthetic data.

[**Live demo**]: https://poojaprajapat0703-byte-ap-agent-streamlit-app-besa9q.streamlit.app/

## The problem

An AP team at a distributor keys in about 300 vendor invoices a month by hand and checks each against a purchase order in Excel. That takes roughly 8 minutes per invoice and still misses duplicates, price differences, wrong GST rates and vendor-name inconsistencies. Some invoices arrive as scans.

## What it does

1. **Reads** digital and scanned PDFs (pdfplumber, RapidOCR).
2. **Extracts** fields with a regex parser and **validates** them (GSTIN checksum, line math, totals).
3. **Calls an LLM only when validation fails.** Responses are cached on disk.
4. **Matches** each invoice against its PO and goods receipt (7 checks) and routes it to **auto-approve, needs-review or reject**, with a confidence score and a plain-English explanation.
5. **Learns:** reviewer corrections are saved as regression test cases and learned rules.
6. **Exports** approved invoices to CSV or Google Sheets, and exposes the system through an MCP server.

```
PDF -> pdfplumber / RapidOCR -> regex parser -> validate (GSTIN checksum, line math, totals)
   |- valid   -> done (no LLM, zero cost)
   |_ invalid -> LLM via LiteLLM Router (Groq / Gemini, disk cache)
-> 3-way match + vendor / duplicate / GST / arithmetic rules -> template explanation
-> review queue -> corrections => test_cases.json + learned_rules.json
-> CSV / Google Sheets export + MCP tools
```

<!-- Add your Excalidraw diagram here: ![Architecture](docs/architecture.png) -->

## Results

60 synthetic invoices (15 scanned), 25 planted problems, scored against `ground_truth.json`.
LLM used for the "Regex + LLM" column: `groq/openai/gpt-oss-120b` on the free tier.

| Metric | Regex only | Regex + LLM |
|---|---|---|
| Field accuracy (11 fields per invoice) | 95.9% | **99.1%** |
| Record accuracy (every field right) | 81.7% | **90.0%** |
| - digital PDFs | 100% | 100% |
| - scanned PDFs | 26.7% | **60.0%** |
| Invoices that needed the LLM | 0% | **16.7%** (10 of 60) |
| Planted problems flagged | 25 / 25* | **24 / 25** |
| False-flag rate (clean invoices flagged) | 22.9% | **2.9%** (1 of 35) |
| Status accuracy (auto-approve / review / reject) | 85.0% | **95.0%** |
| LLM cost (actual) | $0 | $0 (free tier) |

\*Regex-only "flags" 25 of 25 mostly because scans that fail validation go to review, not because the matcher found the problem. That is also why its false-flag rate is high. The hybrid number is the honest one.

**Cache check:** a second `python evals.py` run makes **0 uncached LLM calls**.

Every target in [`docs/scope.md`](docs/scope.md) is met on this dataset: field accuracy ≥ 95%, planted problems flagged ≥ 90%, false flags ≤ 10%, LLM use ≤ 20%.

## Design decisions

**Rules first, LLM second.** Digital invoices are deterministic, so a regex parser plus validation handles them at 100% with no cost or latency. The LLM only sees what validation rejects, which is 16.7% of invoices here. Validation is the gatekeeper: a GSTIN checksum or a line-total mismatch is a cheap, reliable signal that OCR got something wrong.

**Validation decides, not confidence guesses.** Extraction passes only if the arithmetic ties out and the GSTIN is valid. Failed extractions are never silently approved. They go to the LLM, then to a human.

**Thresholds live in one file.** Match tolerances are in [`config.py`](config.py) and are meant to be tuned on your data.

### Match rules

| Check | Pass | Review | Reject |
|---|---|---|---|
| Vendor | name >= 95% similar | 85-95% (likely typo) | not in vendor master |
| Duplicate | none | same vendor + amount, new number | same vendor + invoice no. |
| Unit price vs PO | within 2% | 2-10% | > 10% |
| Quantity vs receipt | <= received | up to +10% | > +10% or no receipt |
| GST | matches HSN rate | unknown HSN / wrong tax type | wrong rate |
| Totals | tie out | gap <= 5 | larger gap |

## What broke (failures I found)

- **The LLM hid a planted error.** INV-0009 had a vendor typo (`Gutpa Agro Foods Pvt td`). The prompt told the model to "fix obvious OCR mistakes", so it restored `Ltd` and the spacing. The remaining swapped letters scored exactly 95%, right at the pass threshold, so the invoice was auto-approved. This is the one missed planted problem. The likely fix is to tell the model to copy names exactly as printed and to move the threshold off the boundary.
- **The LLM shortened item names.** On INV-0018, a clean invoice, it returned "Toor Dal" for "Toor Dal 30kg". None of the lines matched the goods receipt, so it was falsely flagged. This is the single false flag in the hybrid run. A fix is to snap LLM item names to the item master.
- **OCR drops spaces and swaps characters** (`TeaLeaves5kg`, `TI-` read as `Tl-`). I added two small heuristics after inspecting errors: snapping descriptions to the item master and an l/I fix in invoice-number prefixes. They are tuned to this dataset.
- **A review bug.** After a reviewer corrected one field, the code trusted still-wrong line items and rejected the invoice. It now re-validates the corrected invoice.
- **Model names go stale.** The default Gemini and Groq model names returned 404 on first run, and Gemini returned 503 under load. Model names are set through environment variables, and the Router falls back across providers.

## Limitations

- **Synthetic data only.** Real invoices are messier. Only 3 layouts are covered by the regex parser, and anything else falls to the LLM.
- 60 invoices is a small eval set, and the 15 scans are artificial (rasterised, blurred, noised), so treat the numbers as evidence the pipeline works, not as production accuracy.
- The learning loop is narrow: corrections to string fields (vendor name, GSTIN, PO number, invoice number) become learned rules. Numeric corrections are stored as regression cases but not learned. No reviewer corrections had been logged at the time of the results above.
- The MCP server runs locally and its tools respond, but I have **not tested it inside Claude Desktop**.
- Google Sheets export is implemented but untested. CSV export works.
- Not covered: payments, Tally/ERP integration, e-invoice IRN validation, authentication.

## Next steps

- Prompt fix for exact name copying, plus item-master snapping for LLM output (the two failures above).
- Test on a few real (anonymised) invoices and add layouts as needed.
- Tally / ERP integration, audit log and auth.
- Re-run evals after reviewer corrections to measure the learning loop.

## Quick start

```bash
git clone <your-repo-url> && cd ap-agent
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt

copy .env.example .env            # Mac/Linux: cp .env.example .env
# edit .env: add GROQ_API_KEY and/or GEMINI_API_KEY (free tiers) and the model names

python generate_data.py           # 60 invoice PDFs, master data, ground_truth.json (seed 42)
python evals.py                   # regex-only vs hybrid -> baseline.md and data/eval_results.json
python build_demo.py              # precompute the demo snapshot and the go-live report
streamlit run streamlit_app.py    # Upload / Review queue / Dashboard
python mcp_server.py              # MCP server (stdio)
python -m pytest -q tests         # 5 tests (the LLM path is tested with a fake router)
```

`.env` example:

```
GROQ_API_KEY=...
GEMINI_API_KEY=...
PRIMARY_MODEL=groq/openai/gpt-oss-120b
FALLBACK_MODEL=groq/openai/gpt-oss-20b
```

Model names change often. List the models your key can use and set the two variables to current names. Without any API key everything still runs, and invoices that fail validation simply go to the review queue.

## Project layout

| File | Purpose |
|---|---|
| `generate_data.py` | Synthetic vendors, POs, receipts, 60 invoice PDFs, 25 planted problems, `ground_truth.json` |
| `invoice_parser.py` | Regex extraction for 3 layouts and validation (GSTIN checksum, line math, totals) |
| `ocr.py` | RapidOCR for scans, with a Tesseract fallback and disk cache |
| `llm_extract.py` | LiteLLM Router fallback, disk cache, call logging, optional "explain in detail" |
| `pipeline.py` | PDF -> text -> parse -> validate -> LLM only if invalid |
| `matcher.py` | 3-way match and rule checks, status and confidence |
| `feedback.py`, `learned.py` | Corrections -> `test_cases.json` and learned rules |
| `evals.py` | Per-field and per-record accuracy, planted-problem and false-flag metrics, `baseline.md` |
| `streamlit_app.py` | Upload, Review queue and Dashboard pages, plus the **Run demo** button |
| `mcp_server.py` | MCP tools for processing, review and export |
| `export.py` | CSV and Google Sheets export |
| `build_demo.py` | Precomputes demo results and fills `docs/go_live_report.md` |

## Deploy (Streamlit Community Cloud)

Commit `data/` and `cache/` so the demo works without keys. Set the main file to `streamlit_app.py` and leave Secrets empty (the demo never calls an API). `packages.txt` installs the system libraries RapidOCR needs.

## MCP config (Claude Desktop)

```json
{"mcpServers": {"ap-agent": {"command": "C:\\path\\to\\.venv\\Scripts\\python.exe", "args": ["C:\\path\\to\\ap-agent\\mcp_server.py"]}}}
```

Tools: `list_invoices`, `process_invoice`, `get_review_queue`, `approve_invoice`, `reject_invoice`, `get_metrics`, `export_approved`.
