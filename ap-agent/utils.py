"""Small shared helpers: GSTIN checksum, Indian number format, parsing, name similarity."""
import re
from datetime import datetime
from rapidfuzz import fuzz

_ALPHA = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")


def gstin_check_char(first14: str) -> str:
    total = 0
    for i, ch in enumerate(first14):
        v = _ALPHA.index(ch) * (1 if i % 2 == 0 else 2)
        total += v // 36 + v % 36
    return _ALPHA[(36 - total % 36) % 36]


def make_gstin(state_code: str, pan: str, entity: str = "1") -> str:
    base = f"{state_code}{pan}{entity}Z"
    return base + gstin_check_char(base)


def is_valid_gstin(g) -> bool:
    return bool(g) and len(g) == 15 and GSTIN_RE.fullmatch(g) is not None and g[-1] == gstin_check_char(g[:14])


def inr(x: float) -> str:
    """1234567.5 -> '12,34,567.50' (Indian digit grouping)."""
    whole, dec = f"{abs(x):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = head + "," + tail
    return ("-" if x < 0 else "") + whole + "." + dec


def parse_amount(s):
    s = re.sub(r"[^\d.]", "", str(s))
    return float(s) if s else None


_DATE_FORMATS = ["%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d"]


def parse_date(s):
    if not s:
        return None
    s = re.sub(r"(\d)([A-Za-z])", r"\1 \2", re.sub(r"([A-Za-z])(\d)", r"\1 \2", str(s).strip()))
    s = re.sub(r"[,\s]+", " ", s)
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def norm_name(s: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", "", (s or "").lower())).strip()


def squash(s: str) -> str:
    return norm_name(s).replace(" ", "")


def name_score(a: str, b: str) -> float:
    """Similarity ignoring spaces (OCR often drops them)."""
    return fuzz.ratio(squash(a), squash(b))
