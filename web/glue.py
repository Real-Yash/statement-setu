"""Browser glue: calls the existing pipeline modules from Pyodide.

This file does not reimplement parsing or exporting -- it only packs results
into JSON strings that the JavaScript UI can consume.
"""

import json
import sys

sys.path.insert(0, "/app")

from categorize import categorize                    # noqa: E402
from constants import CATEGORIES, SUSPENSE, voucher_type_for  # noqa: E402
from excel_export import write_excel                 # noqa: E402
from extraction import extract                       # noqa: E402
from statement_xml import generate_statement_xml     # noqa: E402
from tally_export import generate_tally_xml          # noqa: E402
from validate import reconcile, summary_stats        # noqa: E402

CATEGORIES_JSON = json.dumps(CATEGORIES)

FIELDS = ("date", "narration", "ref_no", "debit", "credit", "balance",
          "category", "confidence", "flags", "voucher_type")


def _pack(txns, meta, banner=None, account=None):
    if banner is None:
        banner = reconcile(txns)["banner"]
    return json.dumps({
        "transactions": [{k: t.get(k) for k in FIELDS} for t in txns],
        "meta": meta,
        "xml": generate_statement_xml(txns, meta=meta, account=account or {}),
        "tally": generate_tally_xml(txns),
        "stats": summary_stats(txns),
        "banner": banner,
    })


def build_xml(txns, meta, account=None):
    return generate_statement_xml(txns, meta=meta, account=account or {})


def build_tally(txns):
    return generate_tally_xml(txns)


def process(path, password=None):
    """Extract -> reconcile -> categorize (rules only, no model in browser)."""
    try:
        txns, meta = extract(path, password=password)
    except Exception as exc:
        msg = str(exc)
        if ("password" in msg.lower() or "encrypt" in msg.lower()
                or "decrypt" in msg.lower()):
            raise ValueError("PASSWORD_REQUIRED") from exc
        raise
    reconcile(txns)
    txns, _ = categorize(txns, use_model=False)
    return _pack(txns, meta)


def refresh(txns, meta, account=None):
    """Re-validate edited rows and rebuild the XML/Tally views."""
    for t in txns:
        t["flags"] = []
        cat = t.get("category")
        t["category"] = cat if cat in CATEGORIES else SUSPENSE
        t["voucher_type"] = voucher_type_for(
            t.get("debit"), t.get("credit"), t["category"])
    banner = reconcile(txns)["banner"]
    return _pack(txns, meta, banner, account)


def export_excel(txns):
    write_excel(txns, "/tmp/out.xlsx")
    return True
