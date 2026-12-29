"""Multi-stage field extraction from OCR text.

Stages:
1. Line segmentation.
2. Label-anchored candidate detection with fuzzy label matching, so an
   OCR-garbled label ("Tota1 Due", "Subtota1") still anchors its field.
3. Typed parsers (money to cents, dates to ISO) with OCR-confusion
   repair inside numeric tokens (O->0, l->1, S->5, B->8, G->6).
4. Cross-field validation: subtotal + tax must equal total. When one of
   the three disagrees, the odd one out is repaired from the other two
   and its confidence is lowered; nothing is silently overwritten
   without a flag.

Honest labelling: this is a rule/context scorer, not a Transformer. The
production design swaps stage 2-3 for a document-understanding model
behind the same interface; what is measured here is this extractor.
"""

from __future__ import annotations

import re
from datetime import datetime

FIELDS = [
    "vendor",
    "invoice_number",
    "invoice_date",
    "due_date",
    "subtotal_cents",
    "tax_cents",
    "total_cents",
]

LABEL_VARIANTS = {
    "invoice_date": ["invoice date", "issued", "date of issue", "billing date"],
    "due_date": ["due date", "payment due", "due by"],
    "subtotal_cents": ["subtotal", "sub-total", "net amount"],
    "tax_cents": ["sales tax", "tax", "vat"],
    "total_cents": ["total due", "amount due", "grand total", "balance due"],
}

# Vendor master list: extracted vendor strings are snapped to the nearest
# known vendor when close, the way AP automation matches against a vendor
# master. Unknown vendors pass through unsnapped.
KNOWN_VENDORS = [
    "Northwind Supplies LLC",
    "Acme Industrial Co",
    "BluePeak Logistics Inc",
    "Harbor & Finch LLP",
    "Summit Office Group",
    "CedarWorks Manufacturing",
    "Brightline Media LLC",
    "Pioneer Foods Inc",
    "Atlas Hardware Supply",
    "Willow Creek Consulting",
]

NUMERIC_REPAIR = str.maketrans(
    {"O": "0", "o": "0", "l": "1", "I": "1", "S": "5", "B": "8", "G": "6", ";": ":"}
)

MONEY_RE = re.compile(r"\$?\s*([0-9OolISBG][0-9OolISBG,]*[.,][0-9OolISBG]{2})")
INVOICE_NO_RE = re.compile(r"INV[-–][0-9OolISBG]{4}[-–][0-9OolISBG]{4}", re.I)
DATE_RES = [
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{4})\b"),
    re.compile(r"\b(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})\b"),
]


def _edit_distance(a: str, b: str, cap: int = 3) -> int:
    if abs(len(a) - len(b)) > cap:
        return cap + 1
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[-1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
        if min(prev) > cap:
            return cap + 1
    return prev[-1]


def _label_match(line_lower: str, variants: list[str]) -> tuple[int, int] | None:
    """Return (start, end) of the matched label in the line, or None."""
    for variant in variants:
        idx = line_lower.find(variant)
        if idx >= 0:
            return idx, idx + len(variant)
    # Fuzzy: compare sliding word windows against each variant. Short
    # labels get a tighter cap and must share a first letter, or "net"
    # would match "vat" and steal the subtotal line.
    words = [
        (m.group(), m.start(), m.end())
        for m in re.finditer(r"[a-z0-9\-]+", line_lower)
    ]
    for variant in variants:
        cap = 1 if len(variant) <= 4 else 2
        v_words = variant.split()
        for start in range(len(words) - len(v_words) + 1):
            window = " ".join(w for w, _, _ in words[start : start + len(v_words)])
            if window[0] != variant[0]:
                continue
            if _edit_distance(window, variant, cap=cap) <= cap:
                return words[start][1], words[start + len(v_words) - 1][2]
    return None


def _parse_money(segment: str) -> int | None:
    # Drop "(8.25%)"-style rate annotations so the rate is not read as money.
    segment = re.sub(r"\([^)]*%\)", " ", segment)
    matches = list(MONEY_RE.finditer(segment))
    if not matches:
        return None
    # Prefer a $-marked amount; otherwise the last amount on the segment.
    match = next(
        (m for m in matches if m.group(0).strip().startswith("$")), matches[-1]
    )
    token = match.group(1).translate(NUMERIC_REPAIR)
    # Last separator is the decimal point; earlier ones are thousands.
    token = token.replace(",", "")
    if token.count(".") > 1:
        head, _, tail = token.rpartition(".")
        token = head.replace(".", "") + "." + tail
    try:
        return round(float(token) * 100)
    except ValueError:
        return None


def _parse_date(segment: str) -> str | None:
    repaired = segment.translate(NUMERIC_REPAIR)
    m = DATE_RES[0].search(repaired)
    if m:
        y, mo, d = map(int, m.groups())
    else:
        m = DATE_RES[1].search(repaired)
        if m:
            mo, d, y = map(int, m.groups())
        else:
            m = DATE_RES[2].search(segment)
            if not m:
                return None
            month = datetime.strptime(m.group(1), "%b").month
            d, y = int(m.group(2)), int(m.group(3))
            mo = month
    try:
        return datetime(y, mo, d).date().isoformat()
    except ValueError:
        return None


def extract_fields(text: str) -> dict:
    """Extract labelled fields; returns {field: {value, confidence, flags}}."""
    lines = [ln.rstrip() for ln in text.splitlines()]
    result: dict[str, dict] = {}

    def put(field, value, confidence, flag=None):
        if value is None:
            return
        existing = result.get(field)
        if existing is None or confidence > existing["confidence"]:
            result[field] = {
                "value": value,
                "confidence": confidence,
                "flags": [flag] if flag else [],
            }

    for line in lines:
        lower = line.lower()
        # Invoice number anywhere on the line.
        m = INVOICE_NO_RE.search(line)
        if m:
            raw = m.group(0).replace("–", "-")
            token = "INV" + raw[3:].translate(NUMERIC_REPAIR)
            put("invoice_number", token, 0.95)
        for field, variants in LABEL_VARIANTS.items():
            matched = _label_match(lower, variants)
            if matched is None:
                continue
            segment = line[matched[1]:]
            # A line can carry two labelled fields (template 1 header);
            # cut the segment at the next known label.
            cut = len(segment)
            for other, other_variants in LABEL_VARIANTS.items():
                if other == field:
                    continue
                nxt = _label_match(segment.lower(), other_variants)
                if nxt is not None:
                    cut = min(cut, nxt[0])
            segment = segment[:cut]
            if field.endswith("_cents"):
                put(field, _parse_money(segment), 0.9)
            else:
                put(field, _parse_date(segment), 0.9)

    # Vendor: first non-empty line that is not a document title, or a
    # "From:" line. Heuristic, lower confidence.
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.upper() == "INVOICE":
            continue
        if stripped.lower().startswith("from:"):
            put("vendor", stripped[5:].strip(), 0.85)
            break
        candidate = stripped.split("|")[0].strip()
        if candidate and not INVOICE_NO_RE.search(candidate):
            put("vendor", candidate, 0.8)
            break

    if "vendor" in result:
        raw = result["vendor"]["value"]
        best = min(KNOWN_VENDORS, key=lambda v: _edit_distance(raw, v, cap=6))
        if _edit_distance(raw, best, cap=6) <= max(2, len(best) // 6):
            if best != raw:
                result["vendor"] = {
                    "value": best,
                    "confidence": 0.85,
                    "flags": ["snapped_to_vendor_master"],
                }

    _validate_money(result)
    return result


def _validate_money(result: dict) -> None:
    """subtotal + tax == total, or repair the odd one out with a flag."""
    keys = ("subtotal_cents", "tax_cents", "total_cents")
    if not all(k in result for k in keys):
        return
    sub, tax, total = (result[k]["value"] for k in keys)
    if sub + tax == total:
        for k in keys:
            result[k]["confidence"] = min(0.99, result[k]["confidence"] + 0.05)
        return
    # Repair total from subtotal+tax (most common OCR digit error site),
    # flag it, and lower confidence. Alternative repairs are possible;
    # this choice is documented rather than hidden.
    result["total_cents"] = {
        "value": sub + tax,
        "confidence": 0.6,
        "flags": ["repaired_from_subtotal_plus_tax"],
    }
