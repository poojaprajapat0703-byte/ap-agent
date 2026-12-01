"""MCP server: lets Claude Desktop (or any MCP client) drive the AP agent.
Run:  python mcp_server.py            (stdio)      Inspect:  npx @modelcontextprotocol/inspector python mcp_server.py"""
from pathlib import Path
from fastmcp import FastMCP
import config as C
import db
import service

mcp = FastMCP("ap-agent")
service.ensure_data()


def _resolve(name: str) -> Path:
    p = Path(name)
    for cand in (p, C.INVOICES / p.name, C.UPLOADS / p.name):
        if cand.exists():
            return cand
    raise FileNotFoundError(f"{name} not found (try list_invoices)")


def _summary(r: dict) -> dict:
    inv = r["extraction"]
    return {"invoice_file": r["invoice_file"], "status": r["status"], "confidence": r["confidence"], "reviewer_status": r["reviewer_status"],
            "vendor": inv.get("vendor_name"), "invoice_no": inv.get("invoice_no"), "total": inv.get("total"),
            "explanation": r["match"]["explanation"]}


@mcp.tool
def list_invoices() -> list[str]:
    """List the sample invoice PDFs available to process."""
    return sorted(p.name for p in C.INVOICES.glob("*.pdf"))


@mcp.tool
def process_invoice(path: str, use_llm: bool = True) -> dict:
    """Extract, validate and 3-way match one invoice PDF (file name from list_invoices, or a full path)."""
    p = _resolve(path)
    service.process_file(p, use_llm=use_llm)
    return _summary(db.get_result(p.name))


@mcp.tool
def get_review_queue(include_rejected: bool = True) -> list[dict]:
    """Invoices waiting for a human decision (needs_review, and optionally reject)."""
    return [_summary(r) for r in service.review_queue(include_rejected)]


@mcp.tool
def approve_invoice(invoice_file: str, corrections: dict | None = None) -> dict:
    """Approve an invoice. Optional `corrections` e.g. {"vendor_name": "Gupta Agro Foods Pvt Ltd"} are saved as a test case + learned rule."""
    out = service.apply_review(invoice_file, "approved", corrections)
    return {"changes": out["changes"], "new_status": out["match"]["status"], "explanation": out["match"]["explanation"]}


@mcp.tool
def reject_invoice(invoice_file: str) -> dict:
    """Reject an invoice."""
    out = service.apply_review(invoice_file, "rejected")
    return {"new_status": out["match"]["status"]}


@mcp.tool
def get_metrics() -> dict:
    """Processing counts plus the latest eval metrics (accuracy, planted problems caught, false-flag rate, LLM %, cost)."""
    m = service.metrics()
    h = (m.pop("eval") or {}).get("headline") or {}
    keys = ["overall_field_accuracy", "record_accuracy", "planted_flagged", "planted_total", "false_flag_rate", "pct_needing_llm",
            "cost_per_invoice_usd", "paid_equiv_per_invoice_usd"]
    return {**m, "eval": {k: h.get(k) for k in keys}}


@mcp.tool
def export_approved() -> str:
    """Export approved invoices (auto + reviewer) to CSV; returns the file path."""
    return service.export_csv()


if __name__ == "__main__":
    mcp.run()
