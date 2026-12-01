"""LLM fallback through a LiteLLM Router (Gemini Flash first, then Groq), with a disk cache and call logging.
Only called when regex extraction fails validation (or when the user clicks 'Explain in detail')."""
import hashlib
import json
import os
import re
import time
import config as C
import db


class LLMUnavailable(Exception):
    pass


LLM_CACHE = C.CACHE / "llm"
LLM_CACHE.mkdir(parents=True, exist_ok=True)
_router = None

SYSTEM = """You extract fields from Indian GST tax invoices. The text may come from OCR and contain errors
(missing spaces, I/l/1 and O/0 confusion). Fix obvious OCR mistakes. Reply with ONLY a JSON object:
{"invoice_no": str, "invoice_date": "YYYY-MM-DD", "vendor_name": str (the SELLER, not the buyer),
 "vendor_gstin": str (15 chars, seller's), "po_number": str,
 "line_items": [{"description": str, "hsn": str, "qty": int, "unit_price": float, "amount": float}],
 "subtotal": float, "tax_type": "CGST_SGST" or "IGST", "gst_rate": float (total rate, e.g. 18 for 9+9),
 "tax_amount": float (total tax), "total": float}
Numbers must be plain numbers without commas. Use null for anything not present."""


def is_available() -> bool:
    return bool(os.getenv("GEMINI_API_KEY") or os.getenv("GROQ_API_KEY"))


def _get_router():
    global _router
    if _router is not None:
        return _router
    from litellm import Router
    models = []
    for m in (C.PRIMARY_MODEL, C.FALLBACK_MODEL):
        key = os.getenv("GEMINI_API_KEY") if m.startswith("gemini/") else os.getenv("GROQ_API_KEY") if m.startswith("groq/") else None
        if key and m not in [x[1] for x in models]:
            models.append((m.split("/")[0], m, key))
    if not models:
        raise LLMUnavailable("Set GEMINI_API_KEY and/or GROQ_API_KEY to enable the LLM fallback")
    model_list = [{"model_name": "primary" if i == 0 else "fallback", "litellm_params": {"model": m, "api_key": k}}
                  for i, (_, m, k) in enumerate(models)]
    kwargs = {"fallbacks": [{"primary": ["fallback"]}]} if len(models) > 1 else {}
    _router = Router(model_list=model_list, num_retries=2, timeout=60, **kwargs)
    return _router


def complete(system: str, user: str, json_mode: bool, tag: str):
    """Returns (text, meta). meta = model, prompt_tokens, completion_tokens, cost, latency_ms, cache_hit."""
    key = hashlib.sha256((C.PROMPT_VERSION + system + user).encode()).hexdigest()
    f = LLM_CACHE / f"{key}.json"
    if f.exists():
        d = json.loads(f.read_text())
        meta = {**d["meta"], "cache_hit": True, "cost": 0.0, "latency_ms": 0}
        db.log_llm_call(tag, meta["model"], meta["prompt_tokens"], meta["completion_tokens"], 0.0, 0, True)
        return d["text"], meta
    router = _get_router()                       # raises LLMUnavailable without keys
    t0 = time.time()
    try:
        kw = {"response_format": {"type": "json_object"}} if json_mode else {}
        resp = router.completion(model="primary", temperature=0, messages=[
            {"role": "system", "content": system}, {"role": "user", "content": user}], **kw)
    except Exception as e:
        db.log_llm_call(tag, "?", 0, 0, 0.0, int((time.time() - t0) * 1000), False, success=False)
        raise LLMUnavailable(f"LLM call failed: {e}")
    latency = int((time.time() - t0) * 1000)
    try:
        import litellm
        cost = float(litellm.completion_cost(completion_response=resp) or 0.0)
    except Exception:
        cost = 0.0
    text = resp.choices[0].message.content or ""
    meta = {"model": getattr(resp, "model", "?"), "prompt_tokens": resp.usage.prompt_tokens,
            "completion_tokens": resp.usage.completion_tokens, "cost": cost, "latency_ms": latency, "cache_hit": False}
    f.write_text(json.dumps({"text": text, "meta": meta}))
    db.log_llm_call(tag, meta["model"], meta["prompt_tokens"], meta["completion_tokens"], cost, latency, False)
    return text, meta


def _json_from(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    s, e = text.find("{"), text.rfind("}")
    return json.loads(text[s:e + 1])


def extract_with_llm(text: str, tag: str = "extract"):
    """Returns (dict | None, meta)."""
    raw, meta = complete(SYSTEM, "INVOICE TEXT:\n" + text, True, tag)
    try:
        return _json_from(raw), meta
    except Exception:
        return None, meta


def explain_with_llm(invoice: dict, match: dict) -> str:
    prompt = ("You are an accounts-payable assistant. In 3-4 plain sentences, explain to a finance reviewer why this invoice "
              "was flagged and what to check. Be specific with numbers.\n\nINVOICE: " + json.dumps(invoice) +
              "\n\nCHECKS: " + json.dumps(match["checks"]))
    text, _ = complete("You write concise, practical explanations for finance staff.", prompt, False, "explain")
    return text.strip()
