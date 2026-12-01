"""AP Agent - Streamlit UI (Upload, Review queue, Dashboard).  Run: streamlit run streamlit_app.py"""
import json
import pandas as pd
import pdfplumber
import streamlit as st
import config as C
import db
import evals
import llm_extract
import service

st.set_page_config(page_title="AP Agent - Sharma Distributors", page_icon="🧾", layout="wide")
service.ensure_data()
BADGE = {"auto_approve": "🟢 Auto-approve", "needs_review": "🟡 Needs review", "reject": "🔴 Reject"}
LLM_OK = llm_extract.is_available()


@st.cache_data(show_spinner=False)
def preview(path: str):
    with pdfplumber.open(path) as pdf:
        return pdf.pages[0].to_image(resolution=80).original


def find_pdf(name):
    for d in (C.INVOICES, C.UPLOADS):
        if (d / name).exists():
            return d / name


def show_result(res):
    e, m = res["extraction"], res["match"]
    inv = e["invoice"]
    c = st.columns(4)
    c[0].metric("Decision", BADGE[m["status"]])
    c[1].metric("Confidence", f"{m['confidence']:.2f}")
    c[2].metric("Read via", "Digital text" if e["source"] == "digital" else "OCR")
    c[3].metric("LLM used?", "Yes" if e["used_llm"] else "No (regex was enough)")
    (st.success if m["status"] == "auto_approve" else st.warning if m["status"] == "needs_review" else st.error)(m["explanation"])
    if e.get("llm_error"):
        st.info(f"LLM fallback not used: {e['llm_error']}")
    left, right = st.columns(2)
    with left:
        st.caption("Extracted fields")
        st.dataframe(pd.DataFrame([(k, v) for k, v in inv.items() if k != "line_items"], columns=["field", "value"]).astype(str), hide_index=True, use_container_width=True)
        st.caption("Line items")
        st.dataframe(pd.DataFrame(inv["line_items"]), hide_index=True, use_container_width=True)
    with right:
        st.caption("Checks (3-way match + rules)")
        st.dataframe(pd.DataFrame(m["checks"]), hide_index=True, use_container_width=True)
        if e["validation_errors"]:
            st.caption("Validation problems")
            st.write(e["validation_errors"])


def upload_page():
    st.title("Upload invoices")
    st.caption("Digital PDFs are parsed with regex (free). Scans go through OCR. An LLM is only called if validation fails.")
    use_llm = st.toggle("Allow LLM fallback", value=LLM_OK, disabled=not LLM_OK,
                        help=None if LLM_OK else "Set GEMINI_API_KEY and/or GROQ_API_KEY to enable")
    if service.DEMO.exists():
        st.info("Visiting? Click **Run demo** to load precomputed results for all 60 sample invoices (no API calls used).")
        if st.button("▶ Run demo", type="primary"):
            st.success(f"Loaded {service.load_demo()} precomputed results. Open the Review queue or Dashboard.")
    files = st.file_uploader("Drop invoice PDFs", type="pdf", accept_multiple_files=True)
    samples = sorted(p.name for p in C.INVOICES.glob("*.pdf"))
    c1, c2 = st.columns([3, 1])
    pick = c1.selectbox("...or try a sample invoice", samples)
    run_sample = c2.button("Process sample", use_container_width=True)
    if st.button(f"Process all {len(samples)} samples (resets results)"):
        with st.spinner("Processing..."):
            service.process_all(use_llm)
        st.success("Done. Open the Review queue or Dashboard.")
    results = []
    for f in files or []:
        dest = C.UPLOADS / f.name
        dest.write_bytes(f.getbuffer())
        with st.spinner(f"Processing {f.name}"):
            results.append((f.name, service.process_file(dest, use_llm)))
    if run_sample:
        with st.spinner("Processing"):
            results.append((pick, service.process_file(C.INVOICES / pick, use_llm)))
    for name, res in results:
        st.subheader(name)
        show_result(res)


def review_page():
    st.title("Review queue")
    queue = service.review_queue(include_reject=st.toggle("Include 'reject' invoices", value=True))
    if not queue:
        st.success("Nothing waiting. Process invoices on the Upload page first." if not db.list_results() else "Queue is empty.")
        return
    st.caption(f"{len(queue)} invoice(s) waiting")
    label = {r["invoice_file"]: f"{r['invoice_file']}  -  {BADGE[r['status']]}" for r in queue}
    file = st.selectbox("Invoice", list(label), format_func=label.get)
    r = next(x for x in queue if x["invoice_file"] == file)
    inv, m = r["extraction"], r["match"]
    left, right = st.columns([1, 1])
    with left:
        pdf = find_pdf(file)
        if pdf:
            st.image(preview(str(pdf)), use_container_width=True)
    with right:
        (st.warning if m["status"] == "needs_review" else st.error)(m["explanation"])
        if st.button("Explain in detail (LLM)", disabled=not LLM_OK, help=None if LLM_OK else "Needs an API key"):
            try:
                st.info(service.explain_with_llm(inv, m))
            except Exception as ex:
                st.error(str(ex))
        with st.form(f"review_{file}"):
            st.caption("Fix anything the extraction got wrong - corrections become test cases and learned rules.")
            new = {}
            for f in ["vendor_name", "vendor_gstin", "invoice_no", "invoice_date", "po_number"]:
                new[f] = st.text_input(f, inv.get(f) or "")
            cols = st.columns(4)
            for col, f in zip(cols, ["subtotal", "gst_rate", "tax_amount", "total"]):
                new[f] = col.number_input(f, value=float(inv.get(f) or 0.0), step=0.01, format="%.2f")
            st.caption("Line items")
            items = st.data_editor(pd.DataFrame(inv["line_items"]), num_rows="dynamic", hide_index=True, use_container_width=True, key=f"items_{file}")
            new["line_items"] = items.dropna(how="all").to_dict("records")
            a, b = st.columns(2)
            approve, reject = a.form_submit_button("Approve", type="primary"), b.form_submit_button("Reject")
        if approve or reject:
            changed = {k: v for k, v in new.items() if v != inv.get(k) and not (v == "" and inv.get(k) is None)}
            if "line_items" in changed and [{**i, "qty": int(i["qty"])} for i in changed["line_items"]] == inv["line_items"]:
                changed.pop("line_items")
            before = (service.metrics()["eval"] or {}).get("headline") or {}
            try:
                out = service.apply_review(file, "approved" if approve else "rejected", changed or None)
            except ValueError as ex:
                st.error(str(ex))
                return
            if out["changes"]:
                after = evals.run_all(no_llm=not LLM_OK)["headline"]
                st.info(f"Evals re-run with your correction: field accuracy {before.get('overall_field_accuracy', '?')}% -> {after['overall_field_accuracy']}%, "
                        f"regression cases passing {after.get('regression_passing')}/{after.get('regression_cases')}")
            st.success(f"{'Approved' if approve else 'Rejected'}. " + (f"Saved {len(out['changes'])} correction(s) as test cases. " if out["changes"] else "") +
                       f"Re-match result: {BADGE[out['match']['status']]}")
            st.rerun() if not out["changes"] else None
        with st.expander("Checks"):
            st.dataframe(pd.DataFrame(m["checks"]), hide_index=True, use_container_width=True)


def dashboard_page():
    st.title("Dashboard")
    mt = service.metrics()
    ev = mt["eval"]
    c = st.columns([1, 1, 2])
    if c[0].button("Run evals (no API calls)"):
        with st.spinner("Running evals on all 60 invoices..."):
            ev = evals.run_all(no_llm=True)
    if c[1].button("Run evals (with LLM)", disabled=not LLM_OK):
        with st.spinner("Running evals..."):
            ev = evals.run_all(no_llm=False)
    if not ev:
        st.info("No eval results yet. Click 'Run evals' (or `python evals.py`).")
    else:
        h = ev["headline"]
        st.subheader(f"Eval results: {h['name']}")
        k = st.columns(5)
        k[0].metric("Extraction accuracy", f"{h['overall_field_accuracy']}%", help=f"Every field right on {h['record_accuracy']}% of invoices")
        k[1].metric("Planted problems caught", f"{h['planted_flagged']} / {h['planted_total']}",
                    help=f"{h['planted_correct_status']} got the exact expected status; {h['flagged_only_because_extraction_failed']} flagged only because extraction failed")
        k[2].metric("False-flag rate", f"{h['false_flag_rate']}%", help=f"{h['false_flags']} of {h['clean_total']} clean invoices")
        k[3].metric("Needed the LLM", f"{h['pct_needing_llm']}%")
        k[4].metric("Cost / invoice", f"${h['cost_per_invoice_usd']:.4f}", help=f"Paid-equivalent: ${h['paid_equiv_per_invoice_usd']:.4f} per invoice")
        st.caption("Before / after")
        rows = [{"config": x["name"], "field accuracy %": x["overall_field_accuracy"], "record accuracy %": x["record_accuracy"],
                 "scanned record acc. %": x["record_accuracy_scanned"], "% needing LLM": x["pct_needing_llm"],
                 "planted flagged": f"{x['planted_flagged']}/{x['planted_total']}", "false-flag %": x["false_flag_rate"]} for x in ev["configs"]]
        st.dataframe(pd.DataFrame(rows), hide_index=True, use_container_width=True)
        st.bar_chart(pd.Series(h["field_accuracy"], name="accuracy %"))
        if h.get("regression_cases"):
            st.caption(f"Regression suite from reviewer corrections: {h['regression_passing']}/{h['regression_cases']} passing")
        if h["missed"]:
            st.warning("Planted problems that were auto-approved: " + json.dumps(h["missed"]))
    st.divider()
    st.subheader("Live processing stats (this app)")
    k = st.columns(5)
    k[0].metric("Processed", mt["processed"]); k[1].metric("Auto-approved", mt["auto_approve"])
    k[2].metric("Needs review", mt["needs_review"]); k[3].metric("Rejected", mt["reject"]); k[4].metric("Pending in queue", mt["pending_review"])
    ls = mt["llm"]
    st.caption(f"LLM calls logged: {ls['calls']} ({ls['hits']} served from cache) | tokens in/out: {ls['pt']}/{ls['ct']} | avg latency (uncached): {ls['lat']:.0f} ms")
    if st.button("Export approved invoices to CSV"):
        path = service.export_csv()
        st.download_button("Download CSV", open(path, "rb").read(), file_name=path.split("/")[-1], mime="text/csv")


pg = st.navigation([st.Page(upload_page, title="Upload", icon="📤", url_path="upload"),
                    st.Page(review_page, title="Review queue", icon="📝", url_path="review"),
                    st.Page(dashboard_page, title="Dashboard", icon="📊", url_path="dashboard")])
pg.run()
