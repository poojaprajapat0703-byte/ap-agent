import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent.parent))
import config as C
import db
import feedback
import learned
import llm_extract
import matcher
import pipeline
import service
from utils import inr, is_valid_gstin

service.ensure_data()
TRUTH = json.load(open(C.GROUND_TRUTH))


def _seen_entry(t, ext):
    i = ext["invoice"]
    return {"file": t["file"], "vendor_gstin": i["vendor_gstin"], "invoice_no": i["invoice_no"], "total": i["total"]}


def test_gstin_and_inr():
    assert all(is_valid_gstin(v["gstin"]) for v in db.load_masters()["vendors"])
    assert not is_valid_gstin("08AAFCS4521K1Z9")
    assert inr(1234567.5) == "12,34,567.50" and inr(999.9) == "999.90"


def test_digital_invoices_extract_exactly_and_match_expected_status():
    masters, seen = db.load_masters(), []
    for t in TRUTH:
        if t["is_scanned"]:   # scanned originals still count as "already processed" for duplicate detection
            f = t["fields"]
            seen.append({"file": t["file"], "vendor_gstin": f["vendor_gstin"], "invoice_no": f["invoice_no"], "total": f["total"]})
            continue
        ext = pipeline.extract(C.INVOICES / t["file"], use_llm=False, use_learned=False)
        assert not ext["validation_errors"] and not ext["used_llm"], t["invoice_id"]
        assert ext["invoice"]["total"] == t["fields"]["total"]
        m = matcher.match(ext, masters, seen)
        assert m["status"] == t["expected_status"], (t["invoice_id"], t["issue_detail"], m["explanation"])
        seen.append(_seen_entry(t, ext))


def _fake_router(counter, payload):
    def completion(**kw):
        counter.append(1)
        msg = SimpleNamespace(content=json.dumps(payload))
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=SimpleNamespace(prompt_tokens=900, completion_tokens=250), model="fake-model")
    return SimpleNamespace(completion=completion)


def _failing_scan():
    return next(t for t in TRUTH if t["is_scanned"] and pipeline.extract(C.INVOICES / t["file"], use_llm=False)["validation_errors"])


def test_llm_fallback_is_used_once_then_cached(tmp_path, monkeypatch):
    t, calls = _failing_scan(), []
    monkeypatch.setattr(llm_extract, "LLM_CACHE", tmp_path)
    monkeypatch.setattr(llm_extract, "_router", _fake_router(calls, t["fields"]))
    first = pipeline.extract(C.INVOICES / t["file"], use_llm=True, use_learned=False)
    assert first["used_llm"] and not first["validation_errors"] and not first["llm_meta"]["cache_hit"]
    assert first["invoice"]["total"] == t["fields"]["total"]
    second = pipeline.extract(C.INVOICES / t["file"], use_llm=True, use_learned=False)
    assert second["llm_meta"]["cache_hit"] and len(calls) == 1          # cache => zero new LLM calls


def test_llm_unavailable_degrades_to_review(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(llm_extract, "_router", None)
    ext = pipeline.extract(C.INVOICES / _failing_scan()["file"], use_llm=True)
    assert ext["llm_error"] and ext["validation_errors"]
    assert matcher.match(ext, db.load_masters(), [])["status"] == "needs_review"


def test_corrections_become_test_cases_and_learned_rules(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "LEARNED", tmp_path / "learned.json")
    monkeypatch.setattr(C, "TEST_CASES", tmp_path / "cases.json")
    changes = feedback.save_correction("INV-X.pdf", {"vendor_name": "Gutpa Agro Foods Pvt Ltd", "total": 10.0},
                                       {"vendor_name": "Gupta Agro Foods Pvt Ltd", "total": 10.0})
    assert list(changes) == ["vendor_name"] and len(feedback.load_cases()) == 1
    from models import ExtractedInvoice
    inv, applied = learned.apply(ExtractedInvoice(vendor_name="Gutpa Agro Foods Pvt Ltd"))
    assert inv.vendor_name == "Gupta Agro Foods Pvt Ltd" and applied
