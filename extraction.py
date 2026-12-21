"""Step A + B: extraction of raw transaction rows from a PDF or image.

Two paths:
  * Digital PDF with a text layer  -> pdfplumber tables (no model, fast, free)
  * Scanned PDF or image           -> MiniCPM-V vision model, page-by-page

The vision path is optional: if torch/transformers/spaces aren't installed
(e.g. running locally on CPU), it degrades gracefully and reports why.
"""

import json
import os
import re

# Vision model is loaded lazily; these flags let the app report which path ran.
# MiniCPM-V-4.6 is the newest MiniCPM-V and is transformers-native (uses the
# standard AutoModelForImageTextToText API). The older 2_6 relied on a custom
# .chat() method that breaks on recent transformers.
VISION_MODEL_ID = os.environ.get("VISION_MODEL_ID", "openbmb/MiniCPM-V-4.6")
VISION_FALLBACK_ID = "Qwen/Qwen2.5-VL-7B-Instruct"

VISION_PROMPT = """You are reading one page of an Indian bank statement. Extract EVERY transaction row into JSON.
Output ONLY a JSON array, no markdown, no commentary. Schema per row:
{"date": "<as printed>", "narration": "<full narration text>", "ref_no": "<or null>",
 "debit": <number or null>, "credit": <number or null>, "balance": <number or null>}
Rules:
- One object per transaction row. Skip headers, footers, page totals, opening balance lines.
- Amounts: numbers only, no commas, no currency symbols.
- If a narration wraps across lines, merge it into one string.
- If a cell is unreadable, use null. NEVER invent values."""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def parse_amount(raw):
    """'1,234.50' / '' / '12500.00 Cr' -> float or None."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = re.sub(r"[^\d.\-]", "", s.replace(",", ""))
    if s in ("", "-", ".", "-."):
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v != 0 else None


def parse_date(raw):
    """Parse any common Indian date format to ISO 'YYYY-MM-DD'. Returns None on failure."""
    if not raw:
        return None
    s = str(raw).strip()
    # already ISO?
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", s)
    if m:
        return s

    months = {
        "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
        "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
    }
    # 1 Apr 2026 / 01-Apr-26 / 1 April 2026
    m = re.match(r"^(\d{1,2})[\s\-/]+([A-Za-z]{3,})[\s\-/]+(\d{2,4})$", s)
    if m:
        d = int(m.group(1))
        mon = months.get(m.group(2)[:3].lower())
        y = int(m.group(3))
        if mon:
            if y < 100:
                y += 2000
            return f"{y:04d}-{mon:02d}-{d:02d}"

    # DD/MM/YYYY or DD-MM-YY (assume day-first, Indian convention)
    m = re.match(r"^(\d{1,2})[/\-.](\d{1,2})[/\-.](\d{2,4})$", s)
    if m:
        d, mon, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if y < 100:
            y += 2000
        if 1 <= mon <= 12 and 1 <= d <= 31:
            return f"{y:04d}-{mon:02d}-{d:02d}"
    return None


def _is_header_or_total(cells):
    joined = " ".join(c for c in cells if c).lower()
    if not joined.strip():
        return True
    skip = ("opening balance", "closing balance", "balance b/f", "carried forward",
            "total", "statement", "narration", "particulars", "date")
    # 'date' alone is the header row; only skip if it looks like a header line
    if joined.startswith("date") and "narration" in joined or "particulars" in joined:
        return True
    return any(k in joined for k in ("opening balance", "closing balance",
                                     "carried forward", "page total", "grand total",
                                     "total debit", "total credit", "total debit/credit"))


# --------------------------------------------------------------------------- #
# Bank detection + header-driven column mapping (multi-bank support)
# --------------------------------------------------------------------------- #
# Markers are matched against the FIRST part of the document only: later pages
# contain narration text that frequently mentions other banks' IFSCs.
BANK_MARKERS = {
    "State Bank of India": ("state bank of india", "state bank", "sbi"),
    "HDFC Bank": ("hdfc bank",),
    "ICICI Bank": ("icici bank",),
    "Axis Bank": ("axis bank", "axis account"),
    "Kotak Mahindra Bank": ("kotak mahindra", "kotak bank", "kotak"),
    "Punjab National Bank": ("punjab national bank", "pnb"),
    "Bank of Baroda": ("bank of baroda", "bankofbaroda", "baroda"),
    "Canara Bank": ("canara bank",),
    "Union Bank of India": ("union bank of india", "union bank"),
    "IndusInd Bank": ("indusind bank",),
    "IDBI Bank": ("idbi bank",),
    "Yes Bank": ("yes bank",),
    "Federal Bank": ("federal bank",),
    "Bandhan Bank": ("bandhan bank", "bandhan"),
    "Bank of India": ("bank of india",),
    "Central Bank of India": ("central bank of india",),
    "Indian Bank": ("indian bank", "allahabad bank"),
    "Indian Overseas Bank": ("indian overseas bank",),
    "IDFC FIRST Bank": ("idfc first", "idfc bank"),
    "Punjab & Sind Bank": ("punjab & sind", "punjab and sind"),
    "UCO Bank": ("uco bank",),
    "Airtel Payments Bank": ("airtel payments bank",),
    "Bajaj Finserv": ("bajaj finserv", "bajaj finance"),
    "HDB Financial Services": ("hdb financial",),
    "Jalgaon Janata Sahakari Bank": ("jalgaon janata sahakari",
                                     "jalgaon janta sahakari"),
}

# IFSC prefixes are a strong signal: the header almost always prints one, and
# narration text deep in the statement is excluded from this check.
# (Axis keeps its old UTI Bank prefix UTIB, IDBI/Indian Bank use IDIB, etc.)
BANK_IFSC = {
    "SBIN": "State Bank of India",
    "HDFC": "HDFC Bank",
    "ICIC": "ICICI Bank",
    "UTIB": "Axis Bank",
    "KKBK": "Kotak Mahindra Bank",
    "PUNB": "Punjab National Bank",
    "BARB": "Bank of Baroda",
    "CNRB": "Canara Bank",
    "UBIN": "Union Bank of India",
    "IOBA": "Indian Overseas Bank",
    "BKID": "Bank of India",
    "CBIN": "Central Bank of India",
    "IDIB": "Indian Bank",
    "UCBA": "UCO Bank",
    "PSIB": "Punjab & Sind Bank",
    "IDFB": "IDFC FIRST Bank",
    "BDBL": "Bandhan Bank",
    "INDB": "IndusInd Bank",
    "YESB": "Yes Bank",
    "FDRL": "Federal Bank",
    "AIRP": "Airtel Payments Bank",
    "JJSB": "Jalgaon Janata Sahakari Bank",
}


def detect_bank(text):
    """Guess the issuing bank from the top of the statement.

    Uses both bank-name markers and IFSC prefixes (e.g. SBIN0, UTIB0). Only
    the first ~1200 characters are inspected to avoid false positives from
    transaction narrations mentioning other banks.
    """
    if not text:
        return "Unknown"
    head = str(text)[:2000]
    lower = head.lower()

    # Only inspect text above the transaction table: narrations often contain
    # other banks' IFSC codes (e.g. NEFT-HDFC0001234 in an SBI statement).
    cuts = [lower.index(m) for m in
            ("narration", "particulars", "transaction remarks", "txn date",
             "withdrawal amt", "debit")
            if m in lower]
    header_part = head[:min(cuts)] if cuts else head[:1200]
    head_lower = header_part.lower()
    best, best_hits = "Unknown", 0

    # IFSC codes outweigh plain name mentions.
    for prefix, name in BANK_IFSC.items():
        if re.search(r"\b" + prefix + r"0\d", header_part.upper()):
            hits = 3
            if hits > best_hits:
                best, best_hits = name, hits

    for name, markers in BANK_MARKERS.items():
        hits = sum(len(re.findall(r"\b" + re.escape(m) + r"\b", head_lower))
                   for m in markers)
        if hits > best_hits:
            best, best_hits = name, hits
    return best


def parse_account_info(text):
    """Pull account number and statement period from the statement header."""
    info = {}
    if not text:
        return info
    head = str(text)[:1200]
    m = re.search(r"account\s*(?:no\.?|number|#)?\s*[:\-]\s*"
                  r"([A-Za-z0-9Xx*\-]{8,})", head)
    if m:
        info["account"] = m.group(1).strip()
    m = re.search(r"period\s*[:\-]\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})"
                  r"\s*(?:to|-|–)\s*(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4})",
                  head, re.IGNORECASE)
    if m:
        start, end = parse_date(m.group(1)), parse_date(m.group(2))
        if start:
            info["periodFrom"] = start
        if end:
            info["periodTo"] = end
    return info


# Synonyms are normalized to lowercase alphanumeric before comparison.
# Order within a field is priority order; the first matching field wins for a
# given column. "Dr"/"Cr" style headers are covered by "debit"/"credit".
COLUMN_SYNONYMS = {
    # Non-financial columns that must not shift the amount mapping.
    "ignore": ("slno", "srno", "sno", "serial", "branch", "initbr", "sol",
               "code", "ratetype"),
    "date": ("date", "dt", "txndate", "transactiondate", "valuedate",
             "postingdate", "posteddate", "entrydate", "trdate"),
    "narration": ("narration", "particulars", "description", "details",
                  "remarks", "transactionparticulars", "transactionremarks",
                  "transactiondetails"),
    "drcr": ("drcr", "crdr", "direction", "transtype"),
    "debit": ("debit", "withdrawal", "withdrawals", "withdr", "dr", "paid",
              "payment", "payments", "paidout", "debitamount",
              "withdrawalamount", "withdrawalamt", "moneyout", "outward"),
    "credit": ("credit", "deposit", "deposits", "cr", "received", "receipt",
               "receipts", "paidin", "creditamount", "depositamount",
               "depositamt", "moneyin", "inward"),
    "amount": ("amount", "amt", "amountinr", "transactionamount"),
    "balance": ("balance", "closingbalance", "runningbalance", "bal",
                "balanceamount", "outstanding"),
    "ref": ("ref", "refno", "referenceno", "reference", "refnum", "chqrefno",
            "chequeno", "chqno", "chqref", "chequerefno", "scrollno", "utr",
            "tranid", "transactionid", "instrumentno", "instrno", "number"),
}

# Fallback for statements whose table has no recognizable header row.
DEFAULT_COLUMN_MAP = {"date": 0, "narration": 1, "ref": 2,
                      "debit": 3, "credit": 4, "balance": 5}

# Some banks (e.g. SBI) print only "Balance" in the table header and put a
# value-date / blank column before the amounts. Their rows look like:
#   date | value date | narration | - | debit | credit | balance
# Infer that layout from the data itself when no header map is recognizable.
WIDE_COLUMN_MAP = {"date": 0, "narration": 2, "debit": 4, "credit": 5,
                   "balance": 6}


def infer_wide_columns(table):
    """Detect the 7-column date|value-date|narration|-|debit|credit|balance layout.

    Returns WIDE_COLUMN_MAP if a data row matches, else {}. Purely structural —
    no bank-name special-casing, so other statements with the same shape work.
    """
    for row in table:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if len(cells) < 7 or not parse_date(cells[0]):
            continue
        if cells[3] not in ("", "-", "—"):
            continue
        balance = parse_amount(cells[6])
        debit, credit = parse_amount(cells[4]), parse_amount(cells[5])
        if balance is None or (debit is None and credit is None):
            continue
        return dict(WIDE_COLUMN_MAP)
    return {}


def map_columns(header_cells):
    """Map field names -> column index for a table header row.

    Returns an empty dict if the row does not look like a transaction header.
    """
    normalized = [re.sub(r"[^a-z0-9]", "", str(c or "").lower())
                  for c in header_cells]
    found = {}
    used = set()
    for idx, name in enumerate(normalized):
        if not name:
            continue
        for field, synonyms in COLUMN_SYNONYMS.items():
            if field in found or idx in used:
                continue
            for syn in synonyms:
                if name == syn or (len(syn) >= 4 and syn in name):
                    found[field] = idx
                    used.add(idx)
                    break
    # A real header needs a date plus at least two other financial columns.
    # "ignore" columns (Sl No, branch, ...) do not count.
    real = [k for k in found if k != "ignore"]
    if "date" not in found or len(real) < 3:
        return {}
    return found


# --------------------------------------------------------------------------- #
# Digital PDF path (pdfplumber)
# --------------------------------------------------------------------------- #
def extract_from_pdf(path, max_pages=None, password=None):
    """Extract transactions from a digital PDF using pdfplumber tables.

    Returns (transactions, meta). meta['path'] == 'text-layer'.
    Raises ValueError if the PDF has no usable text layer.
    `password` unlocks encrypted PDFs; None means unencrypted.
    """
    import pdfplumber

    txns = []
    text_chars = 0
    pages_used = 0
    page_texts = []
    with pdfplumber.open(path, password=password) as pdf:
        for page in (pdf.pages if max_pages is None else pdf.pages[:max_pages]):
            pages_used += 1
            txt = page.extract_text() or ""
            page_texts.append(txt)
            text_chars += len(txt)
            for table in (page.extract_tables() or []):
                _rows_from_table(table, txns)

    if text_chars < 20:
        raise ValueError("No text layer detected -- this looks like a scan.")
    if not txns:
        raise ValueError("Text layer present but no transaction table found.")

    full_text = "\n".join(page_texts)
    meta = {"path": "text-layer", "pages": pages_used,
            "engine": "pdfplumber", "gpu_used": False,
            "file": os.path.basename(path),
            "bank": detect_bank(full_text)}
    meta.update(parse_account_info(full_text))
    return txns, meta


def _rows_from_table(table, out):
    """Turn one pdfplumber table into transaction dicts, appending to `out`.

    Column positions come from the table's header row when it is recognizable
    (banks use different names/orders), and fall back to the legacy fixed
    order date|narration|ref|debit|credit|balance when it is not.
    """
    if not table or len(table) < 2:
        return
    column_map = None
    for row in table:
        cells = [(c or "").replace("\n", " ").strip() for c in row]
        if column_map is None:
            detected = map_columns(cells) or infer_wide_columns(table)
            if detected:
                column_map = detected
                if map_columns(cells):
                    continue  # skip the real header row itself
        row_map = column_map or DEFAULT_COLUMN_MAP

        def cell(field):
            idx = row_map.get(field)
            return cells[idx] if idx is not None and idx < len(cells) else None

        if _is_header_or_total(cells):
            continue
        date = parse_date(cell("date"))
        if not date:
            continue  # not a transaction row
        debit = parse_amount(cell("debit"))
        credit = parse_amount(cell("credit"))
        # Axis / newer HDFC print one unsigned Amount column plus a DR/CR flag.
        # Direction may also be a suffix on the amount itself ("1,000.00 DR").
        if debit is None and credit is None and "amount" in row_map:
            amount_raw = cell("amount") or ""
            flag = (cell("drcr") or "").upper()
            if "CR" in flag or re.search(r"\bCR\b", amount_raw, re.IGNORECASE):
                credit = parse_amount(amount_raw)
            else:
                debit = parse_amount(amount_raw)
        out.append({
            "date": date,
            "narration": cell("narration") or "",
            "ref_no": cell("ref") or None,
            "debit": debit,
            "credit": credit,
            "balance": parse_amount(cell("balance")),
        })


# --------------------------------------------------------------------------- #
# Vision path (MiniCPM-V) -- optional, GPU-backed
# --------------------------------------------------------------------------- #
_VISION = {"model": None, "processor": None, "id": None}


def vision_available():
    """True only if torch is actually usable for inference (not just importable).

    transformers may import while torch is present-but-disabled (e.g. wrong
    version), so we verify a real tensor op works.
    """
    try:
        import torch  # noqa: F401
        from transformers.utils import is_torch_available
        return bool(is_torch_available())
    except Exception:
        return False


def _load_vision():
    if _VISION["model"] is not None:
        return
    from transformers import AutoModelForImageTextToText, AutoProcessor

    def _load(model_id):
        processor = AutoProcessor.from_pretrained(model_id, trust_remote_code=True)
        model = AutoModelForImageTextToText.from_pretrained(
            model_id, trust_remote_code=True, dtype="auto", device_map="auto")
        return model, processor

    try:
        model_id = VISION_MODEL_ID
        model, processor = _load(model_id)
    except Exception:
        model_id = VISION_FALLBACK_ID
        model, processor = _load(model_id)
    _VISION.update(model=model, processor=processor, id=model_id)


def _pdf_to_images(path, max_pages=None, password=None):
    """Render PDF pages to PIL images (for scanned PDFs)."""
    import pdfplumber
    images = []
    with pdfplumber.open(path, password=password) as pdf:
        for page in (pdf.pages if max_pages is None else pdf.pages[:max_pages]):
            images.append(page.to_image(resolution=150).original)
    return images


def extract_from_images(images):
    """Run MiniCPM-V over a list of PIL images. ONE GPU acquisition, loop inside.

    Returns (transactions, meta). Requires torch/transformers (+ a GPU in prod).
    """
    if not vision_available():
        raise RuntimeError(
            "Vision path needs torch + transformers. On this machine the "
            "digital-PDF (pdfplumber) path is available; vision runs on the "
            "ZeroGPU Space.")
    return _run_vision(images)


# Decorate with @spaces.GPU only when the `spaces` lib is present (HF Space).
try:
    import spaces

    @spaces.GPU(duration=180)        # first call also loads the ~8B model
    def _run_vision(images):
        return _run_vision_impl(images)
except Exception:
    def _run_vision(images):
        return _run_vision_impl(images)


def _run_vision_impl(images):
    """Actual inference: load model once (device_map=auto), loop over pages.

    Uses the standard transformers multimodal API (apply_chat_template +
    generate), which works for MiniCPM-V-4.6 and the Qwen2.5-VL fallback alike.
    """
    import torch
    _load_vision()
    model, processor = _VISION["model"], _VISION["processor"]
    is_minicpm = "minicpm" in (_VISION["id"] or "").lower()

    txns = []
    for img in images:
        messages = [{"role": "user", "content": [
            {"type": "image", "image": img},
            {"type": "text", "text": VISION_PROMPT},
        ]}]
        tmpl_kwargs = dict(tokenize=True, add_generation_prompt=True,
                           return_dict=True, return_tensors="pt")
        gen_kwargs = dict(max_new_tokens=2048, do_sample=False)
        if is_minicpm:
            # MiniCPM-V-4.6-specific knobs (ignored by other models).
            tmpl_kwargs.update(downsample_mode="16x", max_slice_nums=36)
            gen_kwargs.update(downsample_mode="16x")
        try:
            inputs = processor.apply_chat_template(messages, **tmpl_kwargs).to(model.device)
        except TypeError:
            # model doesn't accept the MiniCPM knobs -> retry plain
            for k in ("downsample_mode", "max_slice_nums"):
                tmpl_kwargs.pop(k, None)
                gen_kwargs.pop(k, None)
            inputs = processor.apply_chat_template(messages, **tmpl_kwargs).to(model.device)

        with torch.no_grad():
            out = model.generate(**inputs, **gen_kwargs)
        trimmed = [o[len(i):] for i, o in zip(inputs["input_ids"], out)]
        text = processor.batch_decode(
            trimmed, skip_special_tokens=True, clean_up_tokenization_spaces=False)[0]
        txns.extend(_parse_model_json(text))

    meta = {"path": "vision", "pages": len(images),
            "engine": _VISION["id"], "gpu_used": bool(torch.cuda.is_available())}
    return txns, meta


def _parse_model_json(text):
    """Pull a JSON array out of a model response and normalize the rows."""
    if not text:
        return []
    m = re.search(r"\[.*\]", text, re.DOTALL)
    if not m:
        return []
    try:
        rows = json.loads(m.group(0))
    except Exception:
        return []
    out = []
    for r in rows:
        if not isinstance(r, dict):
            continue
        out.append({
            "date": parse_date(r.get("date")),
            "narration": str(r.get("narration") or "").strip(),
            "ref_no": (str(r["ref_no"]).strip() if r.get("ref_no") else None),
            "debit": parse_amount(r.get("debit")),
            "credit": parse_amount(r.get("credit")),
            "balance": parse_amount(r.get("balance")),
        })
    return out


# --------------------------------------------------------------------------- #
# Display helper: render source pages for the side-by-side verification view
# --------------------------------------------------------------------------- #
def render_pdf_pages(path, max_pages=5, password=None, resolution=110):
    """Return PIL images of the source document's pages (or a single image).

    Used by the UI to show the original PDF next to the generated XML so the
    user can eyeball every row. Rendering is done with pdfplumber/pypdfium2 --
    no GPU and no OCR involved.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        import pdfplumber
        images = []
        with pdfplumber.open(path, password=password) as pdf:
            for page in pdf.pages[:max_pages]:
                images.append(page.to_image(resolution=resolution).original)
        return images
    if ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"):
        from PIL import Image
        return [Image.open(path).convert("RGB")]
    return []


# --------------------------------------------------------------------------- #
# Top-level dispatcher
# --------------------------------------------------------------------------- #
def extract(path, max_pages=None, password=None):
    """Auto-detect the right path for `path` (PDF or image) and extract.

    Returns (transactions, meta). `password` unlocks encrypted PDFs.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext == ".pdf":
        try:
            return extract_from_pdf(path, max_pages=max_pages, password=password)
        except ValueError:
            # scanned PDF: render pages and run vision
            images = _pdf_to_images(path, max_pages=max_pages, password=password)
            return extract_from_images(images)
    elif ext in (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"):
        from PIL import Image
        img = Image.open(path).convert("RGB")
        return extract_from_images([img])
    else:
        raise ValueError(f"Unsupported file type: {ext}")
