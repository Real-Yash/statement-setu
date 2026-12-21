"""End-to-end pipeline tests (pytest).

Deterministic only -- no model required. Vision-extraction accuracy is checked
manually against the scan fixture (see README).
"""

import json
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SAMPLES = os.path.join(ROOT, "samples")

from categorize import categorize_rules, enforce_closed_set  # noqa: E402
from constants import CATEGORY_SET, SUSPENSE  # noqa: E402
from excel_export import write_excel  # noqa: E402
from extraction import (DEFAULT_COLUMN_MAP, detect_bank, extract_from_pdf,  # noqa: E402
                        map_columns, parse_date)
from statement_xml import generate_statement_xml  # noqa: E402
from tally_export import generate_tally_xml  # noqa: E402
from validate import reconcile  # noqa: E402


@pytest.fixture(scope="module")
def truth():
    with open(os.path.join(SAMPLES, "sample_digital_truth.json"), encoding="utf-8") as f:
        return json.load(f)


# 1. Extraction (digital) ---------------------------------------------------- #
def test_extraction_digital_exact(truth):
    txns, meta = extract_from_pdf(os.path.join(SAMPLES, "sample_digital.pdf"))
    assert meta["path"] == "text-layer"
    assert meta["gpu_used"] is False
    assert len(txns) == len(truth) == 40
    for got, want in zip(txns, truth):
        assert got["date"] == want["date"]
        assert got["debit"] == want["debit"]
        assert got["credit"] == want["credit"]
        assert got["balance"] == want["balance"]
        assert got["narration"].strip() == want["narration"].strip()


# 2. Balance reconciliation -------------------------------------------------- #
def test_reconcile_clean(truth):
    txns = [dict(t) for t in truth]
    result = reconcile(txns)
    assert result["reconciled"] == result["total"]
    assert result["total"] == 39  # 40 rows, 39 consecutive pairs
    assert "✅" in result["banner"]


def test_reconcile_flags_corrupted_row(truth):
    txns = [dict(t) for t in truth]
    txns[10]["balance"] = txns[10]["balance"] + 999.0  # corrupt one balance
    result = reconcile(txns)
    assert txns[10]["flags"], "corrupted row must be flagged"
    # the mismatch is detected on the corrupted row and its neighbour
    assert result["reconciled"] < result["total"]


# 3. Date parsing ------------------------------------------------------------ #
@pytest.mark.parametrize("raw", ["01/04/2026", "01-04-26", "1 Apr 2026",
                                 "2026-04-01", "1-April-2026", "01.04.2026"])
def test_date_parsing(raw):
    assert parse_date(raw) == "2026-04-01"


# 4. Categorization rules (deterministic) ------------------------------------ #
CANNED = [
    ("SALARY APR 2026 - STAFF PAYROLL", None, 50000.0, "Salary & Wages"),
    ("UPI/DR/123/SHARMA RENT/office rent", 35000.0, None, "Office Rent"),
    ("GST PMT-CBIC-GSTR3B", 18900.0, None, "GST Payment"),
    ("TDS PMT-CPC Q4", 9400.0, None, "TDS Payment"),
    ("INCOME TAX-ADVANCE TAX CBDT", 35000.0, None, "Income Tax Payment"),
    ("ATM CSH WDL/AXIS", 10000.0, None, "Cash Withdrawal"),
    ("CSH DEP/BRANCH CASH DEPOSIT", None, 50000.0, "Cash Deposit"),
    ("BSNL BROADBAND INTERNET BILL", 1499.0, None, "Telephone & Internet"),
    ("ELECTRICITY KESCO BILL", 8920.0, None, "Electricity & Utilities"),
    ("BANK CHRG-SMS CHGS", 23.6, None, "Bank Charges"),
    ("LIC OF INDIA PREMIUM POLICY", 9800.0, None, "Insurance"),
    ("HDFC HOME LOAN EMI", 28750.0, None, "Loan EMI"),
    ("INT CREDIT-FIXED DEPOSIT INTEREST", None, 4521.0, "Interest Received"),
    ("IRCTC RAIL TICKET TRAVEL", 3450.0, None, "Travel & Conveyance"),
    ("DRAWINGS-PROPRIETOR PERSONAL", 30000.0, None, "Drawings"),
]


@pytest.mark.parametrize("narration,debit,credit,expected", CANNED)
def test_categorization_rules(narration, debit, credit, expected):
    txn = {"narration": narration, "debit": debit, "credit": credit}
    result = categorize_rules(txn)
    assert result is not None, f"no rule matched: {narration}"
    assert result[0] == expected


# 5. Closed-set guarantee ---------------------------------------------------- #
def test_closed_set_rejects_invented_category():
    cat, conf = enforce_closed_set("Crypto Trading", 0.99)
    assert cat == SUSPENSE
    cat, conf = enforce_closed_set("Office Rent", 0.3)  # below floor
    assert cat == SUSPENSE
    cat, conf = enforce_closed_set("Office Rent", 0.9)
    assert cat == "Office Rent"
    assert cat in CATEGORY_SET


# 6. Tally XML --------------------------------------------------------------- #
def test_tally_xml_wellformed_and_balanced(truth):
    from lxml import etree
    txns = [dict(t, category="Suspense / Unclassified",
                 voucher_type=("Payment" if t["debit"] else "Receipt"))
            for t in truth]
    xml = generate_tally_xml(txns)
    root = etree.fromstring(xml.encode("utf-8"))
    vouchers = root.findall(".//VOUCHER")
    assert len(vouchers) == len(truth)
    for v in vouchers:
        amounts = [float(a.text) for a in v.findall(".//AMOUNT")]
        assert len(amounts) == 2
        assert abs(sum(amounts)) < 0.01, "debit/credit must net to zero per voucher"


# 7. Excel ------------------------------------------------------------------- #
def test_excel_export(truth, tmp_path):
    from openpyxl import load_workbook
    txns = [dict(t, category="Suspense / Unclassified") for t in truth]
    out = os.path.join(tmp_path, "out.xlsx")
    write_excel(txns, out)
    wb = load_workbook(out)
    ws = wb.active
    # header + 40 rows + totals row
    assert ws.max_row == 1 + len(truth) + 1
    total_debit = sum(t["debit"] or 0 for t in truth)
    # totals row, Debit column (4)
    assert abs(ws.cell(row=ws.max_row, column=4).value - round(total_debit, 2)) < 0.01


# 8. Bank detection ---------------------------------------------------------- #
@pytest.mark.parametrize("header,expected", [
    ("HDFC Bank Ltd — Account Statement", "HDFC Bank"),
    ("ICICI BANK Account Statement", "ICICI Bank"),
    ("AXIS BANK Statement of Account", "Axis Bank"),
    ("STATE BANK STYLE DEMO — Account Statement", "State Bank of India"),
])
def test_detect_bank(header, expected):
    assert detect_bank(header) == expected


def test_detect_bank_unknown():
    assert detect_bank("Some random document") == "Unknown"


# 9. Multi-bank column mapping ------------------------------------------------ #
@pytest.mark.parametrize("header,expected", [
    (["Date", "Narration", "Ref No", "Debit", "Credit", "Balance"],
     dict(DEFAULT_COLUMN_MAP)),
    (["Txn Date", "Particulars", "Withdrawal", "Deposit", "Closing Balance"],
     {"date": 0, "narration": 1, "debit": 2, "credit": 3, "balance": 4}),
    (["Value Date", "Description", "Dr", "Cr", "Balance", "Ref"],
     {"date": 0, "narration": 1, "debit": 2, "credit": 3, "balance": 4,
      "ref": 5}),
    (["DATE", "PARTICULARS", "DEBIT AMOUNT", "CREDIT AMOUNT", "BALANCE"],
     {"date": 0, "narration": 1, "debit": 2, "credit": 3, "balance": 4}),
])
def test_column_mapping(header, expected):
    assert map_columns(header) == expected


def test_column_mapping_rejects_data_row():
    assert map_columns(["01/04/2026", "SALARY CREDIT", "", "50000.00", "150000.00"]) == {}


@pytest.mark.parametrize("header,expected", [
    ("AXIS BANK Statement IFSC UTIB0001234", "Axis Bank"),
    ("State Bank of India IFSC SBIN0005411", "State Bank of India"),
    ("HDFC BANK IFSC HDFC0001116", "HDFC Bank"),
])
def test_detect_bank_by_ifsc(header, expected):
    assert detect_bank(header) == expected


def test_amount_column_with_drcr_flag():
    from extraction import _rows_from_table
    header = ["Tran Date", "Chq No", "Particulars", "Amount(INR)",
              "DR/CR", "Balance"]
    assert map_columns(header)["amount"] == 3
    assert map_columns(header)["drcr"] == 4
    out = []
    _rows_from_table([
        header,
        ["01-04-2026", "", "UPI payment", "1,000.00", "DR", "9,000.00"],
        ["02-04-2026", "", "Salary credit", "2,000.00", "CR", "11,000.00"],
    ], out)
    assert out[0]["debit"] == 1000.0 and out[0]["credit"] is None
    assert out[1]["credit"] == 2000.0 and out[1]["debit"] is None


# 10. Generic Statement XML --------------------------------------------------- #
def test_statement_xml_wellformed_and_complete(truth):
    from lxml import etree
    txns = [dict(t, category="Suspense / Unclassified", confidence=0.9,
                 flags=["balance mismatch"]) for t in truth]
    xml = generate_statement_xml(
        txns,
        meta={"bank": "HDFC Bank", "path": "text-layer", "engine": "pdfplumber",
              "pages": 2, "account": "XXXX1234", "periodFrom": "2026-04-01",
              "periodTo": "2026-04-30"},
        account={"name": "Anil"},
        generated_at="2026-12-21T00:00:00+00:00",
    )
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.get("currency") == "INR"
    assert root.find("Source").get("bank") == "HDFC Bank"
    acct = root.find("Account")
    assert acct.get("name") == "Anil"
    assert acct.get("number") == "XXXX1234"
    assert acct.get("periodFrom") == "2026-04-01"
    nodes = root.findall(".//Transaction")
    assert len(nodes) == len(truth)
    assert nodes[0].get("id") == "1"
    assert nodes[0].findtext("Date") == truth[0]["date"]
    assert nodes[0].findtext("Flags/Flag") == "balance mismatch"
    summary = root.find("Summary")
    assert summary.get("transactionCount") == str(len(truth))
    assert summary.get("flaggedRows") == str(len(truth))


def test_statement_xml_escapes_special_characters():
    from lxml import etree
    txns = [{"date": "2026-04-01", "narration": "ACME & Sons <invoice>"}]
    xml = generate_statement_xml(txns, generated_at="2026-01-01T00:00:00+00:00")
    root = etree.fromstring(xml.encode("utf-8"))
    assert root.findtext(".//Narration") == "ACME & Sons <invoice>"


# 11. UI-side verification flow ---------------------------------------------- #
def test_process_file_returns_pdf_and_tabular_panels():
    import app as ui
    result = ui.process_file(os.path.join(SAMPLES, "sample_digital.pdf"),
                             None, "No", "")
    assert len(result) == 6
    txns, table, status, meta, pages, xml = result
    assert len(txns) == 40
    assert len(pages) >= 1
    assert pages[0].mode == "RGB"
    assert list(table.columns) == ui.TABLE_COLS
    assert len(table) == 40
    assert "✅" in status
    from lxml import etree
    assert len(etree.fromstring(xml.encode("utf-8")).findall(".//Transaction")) == 40


def test_password_toggle_no_ignores_stray_password():
    import app as ui
    result = ui.process_file(os.path.join(SAMPLES, "sample_digital.pdf"),
                             None, "No", "wrong-password")
    assert len(result[0]) == 40, "toggle=No must not attempt decryption"


def test_apply_table_edits_updates_state_and_xml():
    from validate import summary_stats
    import app as ui
    txns, table, _, meta, _, _ = ui.process_file(
        os.path.join(SAMPLES, "sample_digital.pdf"), None, "No", "")
    table.loc[0, "Credit"] = 45001.0
    new_txns, new_table, msg, new_xml = ui.apply_table_edits(txns, table, meta)
    assert new_txns[0]["credit"] == 45001.0
    assert "<Credit>45001.00</Credit>" in new_xml
    assert summary_stats(new_txns)["total_credit"] == 900564.0
    assert "applied" in msg.lower()
