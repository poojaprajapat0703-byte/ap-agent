"""SQLite storage: master data, processing results, LLM call log."""
import json
import sqlite3
from datetime import datetime
import config as C

SCHEMA = """
CREATE TABLE IF NOT EXISTS vendors(vendor_id TEXT PRIMARY KEY, name TEXT, gstin TEXT, state_code TEXT,
    category TEXT, gst_rate REAL, address TEXT);
CREATE TABLE IF NOT EXISTS pos(po_number TEXT PRIMARY KEY, vendor_id TEXT, po_date TEXT, lines_json TEXT);
CREATE TABLE IF NOT EXISTS grns(grn_number TEXT PRIMARY KEY, po_number TEXT, grn_date TEXT, lines_json TEXT);
CREATE TABLE IF NOT EXISTS results(
    invoice_file TEXT PRIMARY KEY, source TEXT, used_llm INTEGER, extraction_confidence REAL,
    validation_errors TEXT, extraction_json TEXT, original_json TEXT, match_json TEXT,
    status TEXT, confidence REAL, reviewer_status TEXT, processed_at TEXT);
CREATE TABLE IF NOT EXISTS llm_calls(
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, tag TEXT, model TEXT, prompt_tokens INTEGER,
    completion_tokens INTEGER, cost REAL, latency_ms INTEGER, cache_hit INTEGER, success INTEGER);
"""


def connect():
    con = sqlite3.connect(C.DB_PATH, check_same_thread=False)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    with connect() as con:
        con.executescript(SCHEMA)


def seed_masters(vendors, pos, grns):
    init_db()
    with connect() as con:
        for t in ("vendors", "pos", "grns"):
            con.execute(f"DELETE FROM {t}")
        con.executemany("INSERT INTO vendors VALUES(?,?,?,?,?,?,?)",
                        [(v["vendor_id"], v["name"], v["gstin"], v["state_code"], v["category"], v["gst_rate"], v["address"]) for v in vendors])
        con.executemany("INSERT INTO pos VALUES(?,?,?,?)",
                        [(p["po_number"], p["vendor_id"], p["po_date"], json.dumps(p["lines"])) for p in pos])
        con.executemany("INSERT INTO grns VALUES(?,?,?,?)",
                        [(g["grn_number"], g["po_number"], g["grn_date"], json.dumps(g["lines"])) for g in grns])


def load_masters():
    init_db()
    with connect() as con:
        vendors = [dict(r) for r in con.execute("SELECT * FROM vendors")]
        pos = {r["po_number"]: {"vendor_id": r["vendor_id"], "po_date": r["po_date"], "lines": json.loads(r["lines_json"])}
               for r in con.execute("SELECT * FROM pos")}
        grns = {}
        for r in con.execute("SELECT * FROM grns"):
            grns.setdefault(r["po_number"], []).append({"grn_number": r["grn_number"], "lines": json.loads(r["lines_json"])})
    return {"vendors": vendors, "pos": pos, "grns": grns}


def has_data() -> bool:
    if not C.DB_PATH.exists():
        return False
    init_db()
    with connect() as con:
        return con.execute("SELECT COUNT(*) FROM vendors").fetchone()[0] > 0


# ---- results ------------------------------------------------------------
def save_result(file, extraction: dict, match: dict, original=None):
    inv = extraction["invoice"]
    with connect() as con:
        old = con.execute("SELECT original_json FROM results WHERE invoice_file=?", (file,)).fetchone()
        orig = original or (old["original_json"] if old and old["original_json"] else json.dumps(inv))
        con.execute("INSERT OR REPLACE INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
            file, extraction["source"], int(extraction["used_llm"]), extraction["extraction_confidence"],
            json.dumps(extraction["validation_errors"]), json.dumps(inv), orig, json.dumps(match),
            match["status"], match["confidence"], None, datetime.now().isoformat(timespec="seconds")))


def update_after_review(file, inv: dict, match: dict, reviewer_status: str):
    with connect() as con:
        con.execute("UPDATE results SET extraction_json=?, match_json=?, status=?, confidence=?, reviewer_status=? WHERE invoice_file=?",
                    (json.dumps(inv), json.dumps(match), match["status"], match["confidence"], reviewer_status, file))


def _row(r):
    d = dict(r)
    for k in ("validation_errors", "extraction_json", "original_json", "match_json"):
        d[k.replace("_json", "")] = json.loads(d.pop(k)) if d.get(k) else None
    return d


def get_result(file):
    with connect() as con:
        r = con.execute("SELECT * FROM results WHERE invoice_file=?", (file,)).fetchone()
    return _row(r) if r else None


def list_results():
    with connect() as con:
        return [_row(r) for r in con.execute("SELECT * FROM results ORDER BY rowid")]


def clear_results():
    with connect() as con:
        con.execute("DELETE FROM results")


# ---- LLM call log -------------------------------------------------------
def log_llm_call(tag, model, prompt_tokens, completion_tokens, cost, latency_ms, cache_hit, success=True):
    init_db()
    with connect() as con:
        con.execute("INSERT INTO llm_calls(ts,tag,model,prompt_tokens,completion_tokens,cost,latency_ms,cache_hit,success) VALUES(?,?,?,?,?,?,?,?,?)",
                    (datetime.now().isoformat(timespec="seconds"), tag, model, prompt_tokens, completion_tokens, cost,
                     latency_ms, int(cache_hit), int(success)))


def llm_stats():
    init_db()
    with connect() as con:
        r = con.execute("""SELECT COUNT(*) calls, COALESCE(SUM(cache_hit),0) hits, COALESCE(SUM(cost),0) cost,
                           COALESCE(SUM(prompt_tokens),0) pt, COALESCE(SUM(completion_tokens),0) ct,
                           COALESCE(AVG(CASE WHEN cache_hit=0 THEN latency_ms END),0) lat FROM llm_calls""").fetchone()
    return dict(r)


def restore_rows(rows):
    """Load a precomputed snapshot of results (used by the 'Run demo' button; no pipeline, no API calls)."""
    init_db()
    with connect() as con:
        con.execute("DELETE FROM results")
        for r in rows:
            con.execute("INSERT INTO results VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", (
                r["invoice_file"], r["source"], r["used_llm"], r["extraction_confidence"], json.dumps(r["validation_errors"]),
                json.dumps(r["extraction"]), json.dumps(r["original"]), json.dumps(r["match"]), r["status"], r["confidence"],
                r["reviewer_status"], r["processed_at"]))
