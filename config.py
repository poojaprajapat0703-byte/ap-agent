"""Central configuration: paths, thresholds, catalog, LLM settings."""
import os
from pathlib import Path
from dotenv import load_dotenv
load_dotenv()
from utils import make_gstin

ROOT = Path(__file__).parent
DATA = ROOT / "data"
INVOICES = DATA / "invoices"
UPLOADS = DATA / "uploads"
CACHE = ROOT / "cache"
DB_PATH = DATA / "ap.db"
GROUND_TRUTH = DATA / "ground_truth.json"
TEST_CASES = DATA / "test_cases.json"
LEARNED = DATA / "learned_rules.json"
EVAL_RESULTS = DATA / "eval_results.json"
BASELINE_MD = ROOT / "baseline.md"
EXPORTS = DATA / "exports"

# ---- The client (buyer) -------------------------------------------------
BUYER = {
    "name": "Sharma Distributors",
    "address": "Plot 14, Industrial Area, Jaipur, Rajasthan 302013",
    "state_code": "08",
    "gstin": make_gstin("08", "AAFCS4521K"),
}

# ---- Matching thresholds (tune on your data) ----------------------------
VENDOR_PASS = 95          # name similarity >= this: pass
VENDOR_REVIEW = 85        # between REVIEW and PASS: likely typo -> review
PRICE_PASS_PCT = 2.0      # |invoice - PO| within 2%: pass
PRICE_REVIEW_PCT = 10.0   # 2-10%: review, above: reject
QTY_REVIEW_PCT = 10.0     # invoiced > received by <=10%: review, above: reject
TOTAL_PASS = 0.05         # rupees; arithmetic must tie out
TOTAL_REVIEW = 5.0        # small rounding gap -> review, larger -> reject
AUTO_APPROVE_MIN_CONF = 0.75

# ---- Catalog: category -> GST rate and items (desc, HSN, min price, max price)
CATALOG = {
    "Grocery": {"rate": 5, "items": [
        ("Basmati Rice 25kg", "1006", 1800, 2200), ("Sunflower Oil 15L", "1512", 1900, 2300),
        ("Toor Dal 30kg", "0713", 3200, 3800), ("Sugar 50kg", "1701", 2100, 2400),
        ("Tea Leaves 5kg", "0902", 1400, 1900)]},
    "Electronics": {"rate": 18, "items": [
        ("Phone Charger 20W", "8504", 250, 400), ("USB-C Cable 1m", "8544", 90, 180),
        ("Power Bank 10000mAh", "8507", 700, 1100), ("Wireless Mouse", "8471", 300, 650),
        ("Extension Board 4 Socket", "8536", 280, 450)]},
    "Stationery": {"rate": 12, "items": [
        ("Notebook A4 Pack of 12", "4820", 450, 700), ("Ball Pens Box of 50", "9608", 180, 320),
        ("Copier Paper A4 Ream", "4802", 220, 330), ("Stapler Pack of 10", "8472", 500, 850),
        ("File Folders Pack of 20", "4820", 260, 420)]},
    "Household": {"rate": 18, "items": [
        ("Detergent Powder 5kg", "3402", 420, 650), ("Dishwash Liquid 5L", "3402", 380, 560),
        ("Floor Cleaner 5L", "3402", 300, 480), ("Hand Wash 5L", "3401", 350, 520),
        ("Toilet Cleaner 5L", "3402", 330, 500)]},
}
HSN_GST = {h: c["rate"] for c in CATALOG.values() for _, h, _, _ in c["items"]}

# ---- LLM (all free tiers; verify current model names in your provider docs)
PRIMARY_MODEL = os.getenv("PRIMARY_MODEL", "gemini/gemini-2.5-flash")
FALLBACK_MODEL = os.getenv("FALLBACK_MODEL", "groq/llama-3.3-70b-versatile")
PROMPT_VERSION = "v1"
# "Paid-equivalent" price used only to show what the same calls WOULD cost (USD per 1M tokens).
# Update to the current price of the model you compare against.
PAID_EQUIV_IN_PER_M = float(os.getenv("PAID_EQUIV_IN_PER_M", "0.30"))
PAID_EQUIV_OUT_PER_M = float(os.getenv("PAID_EQUIV_OUT_PER_M", "2.50"))

for p in (DATA, INVOICES, UPLOADS, CACHE, EXPORTS):
    p.mkdir(parents=True, exist_ok=True)
