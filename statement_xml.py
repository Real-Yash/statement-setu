"""Bank-agnostic Statement XML export (the primary deliverable).

Unlike ``tally_export.py`` (which emits Tally voucher XML for accounting
software), this module emits a clean, general-purpose representation of the
statement itself. It is deliberately simple so it can be consumed by any
tool, validated against a schema, or transformed with XSLT.

Output shape::

    <?xml version="1.0" encoding="UTF-8"?>
    <BankStatement currency="INR" generatedAt="...">
      <Source file="statement.pdf" path="text-layer" engine="pdfplumber"
              pages="2" bank="State Bank of India"/>
      <Account name="..." number="..." periodFrom="2026-04-01"
               periodTo="2026-04-30"/>
      <Summary transactionCount="40" totalDebit="..." totalCredit="..."
               net="..." flaggedRows="0"/>
      <Transactions>
        <Transaction id="1" ref="512345">
          <Date>2026-04-01</Date>
          <Narration>...</Narration>
          <Credit>45000.00</Credit>
          <Balance>197340.50</Balance>
          <Category>Sales / Receipts from Debtors</Category>
          <Confidence>1.0</Confidence>
          <Flags><Flag>...</Flag></Flags>
        </Transaction>
      </Transactions>
    </BankStatement>

Missing optional values are omitted rather than written as empty elements.
All text is escaped by ElementTree, so narration text containing ``&`` or
``<`` is safe.
"""

from datetime import datetime, timezone
from xml.dom import minidom
from xml.etree import ElementTree as ET

from validate import summary_stats


def _pretty(root):
    """Serialize an ElementTree root as indented UTF-8 bytes."""
    raw = ET.tostring(root, encoding="utf-8")
    return minidom.parseString(raw).toprettyxml(indent="  ", encoding="UTF-8")


def _amount(parent, tag, value):
    """Add <tag>12.34</tag> only when `value` is a real, non-zero amount."""
    if value is None or value == 0:
        return
    ET.SubElement(parent, tag).text = f"{float(value):.2f}"


def generate_statement_xml(transactions, meta=None, account=None,
                           currency="INR", generated_at=None):
    """Return a well-formed Statement XML string for `transactions`.

    Args:
        transactions: list of txn dicts from the pipeline.
        meta: extraction metadata dict (bank, path, engine, pages, period...).
        account: optional dict with `name` and/or `number` overrides.
        currency: ISO currency code, written as an attribute.
        generated_at: override timestamp (useful for deterministic tests).
    """
    meta = meta or {}
    account = account or {}
    txns = list(transactions or [])

    root = ET.Element("BankStatement", {
        "currency": currency,
        "generatedAt": generated_at or datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
    })

    src = ET.SubElement(root, "Source")
    for key in ("file", "path", "engine", "pages", "bank"):
        val = meta.get(key)
        if val not in (None, ""):
            src.set(key, str(val))

    acct = ET.SubElement(root, "Account")
    acct_values = {key: account.get(key, meta.get(key))
                   for key in ("name", "number", "periodFrom", "periodTo")}
    # Extraction stores the detected account number under "account".
    if not acct_values.get("number") and meta.get("account"):
        acct_values["number"] = meta["account"]
    for key, val in acct_values.items():
        if val not in (None, ""):
            acct.set(key, str(val))

    stats = summary_stats(txns)
    flagged = sum(1 for t in txns if t.get("flags"))
    ET.SubElement(root, "Summary", {
        "transactionCount": str(stats["count"]),
        "totalDebit": f"{stats['total_debit']:.2f}",
        "totalCredit": f"{stats['total_credit']:.2f}",
        "net": f"{stats['net']:.2f}",
        "flaggedRows": str(flagged),
    })

    container = ET.SubElement(root, "Transactions")
    for i, t in enumerate(txns, start=1):
        attrs = {"id": str(i)}
        ref = t.get("ref_no")
        if ref not in (None, ""):
            attrs["ref"] = str(ref)
        node = ET.SubElement(container, "Transaction", attrs)

        for tag, key in (("Date", "date"), ("Narration", "narration")):
            val = t.get(key)
            if val not in (None, ""):
                ET.SubElement(node, tag).text = str(val)

        _amount(node, "Debit", t.get("debit"))
        _amount(node, "Credit", t.get("credit"))
        _amount(node, "Balance", t.get("balance"))

        cat = t.get("category")
        if cat not in (None, ""):
            ET.SubElement(node, "Category").text = str(cat)
        conf = t.get("confidence")
        if conf not in (None, ""):
            ET.SubElement(node, "Confidence").text = f"{float(conf):.2f}"

        flags = t.get("flags") or []
        if flags:
            flags_node = ET.SubElement(node, "Flags")
            for flag in flags:
                ET.SubElement(flags_node, "Flag").text = str(flag)

    return _pretty(root).decode("utf-8")


def write_statement_xml(transactions, path, meta=None, account=None,
                        currency="INR", generated_at=None):
    """Write Statement XML to `path` (UTF-8). Returns the path."""
    xml = generate_statement_xml(
        transactions, meta=meta, account=account, currency=currency,
        generated_at=generated_at)
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    return path
