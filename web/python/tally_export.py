"""Tally Prime compatible XML export.

Produces the same shape Tally itself writes/reads:

    <ENVELOPE>
      <HEADER><TALLYREQUEST>Import Data</TALLYREQUEST></HEADER>
      <BODY><IMPORTDATA>
        <REQUESTDESC>
          <REPORTNAME>All Masters</REPORTNAME>
          <STATICVARIABLES>
            <SVOverwriteImpVch>Yes</SVOverwriteImpVch>
            <SVCURRENTCOMPANY>...</SVCURRENTCOMPANY>
          </STATICVARIABLES>
        </REQUESTDESC>
        <REQUESTDATA>
          <TALLYMESSAGE> ... <LEDGER> ... </LEDGER> ... </TALLYMESSAGE>
          <TALLYMESSAGE> ... <VOUCHER> ... </VOUCHER> ... </TALLYMESSAGE>
        </REQUESTDATA>
      </IMPORTDATA></BODY>
    </ENVELOPE>

Sign convention (verified against a Tally Prime export):
  Receipt : other ledger deemed-No  / positive; bank ledger deemed-Yes / negative
  Payment : other ledger deemed-Yes / negative; bank ledger deemed-No  / positive
Each voucher's two AMOUNTs sum to zero.
"""

from xml.sax.saxutils import escape

from constants import CONTRA, voucher_type_for

TALLY_MESSAGE = '   <TALLYMESSAGE xmlns:UDF="TallyUDF">'
PERSISTED_VIEW = "Accounting Voucher View"


def _tally_date(iso):
    """'2026-04-01' -> '20260401'."""
    if not iso:
        return ""
    parts = str(iso).split("-")
    if len(parts) == 3:
        return f"{parts[0]}{parts[1]}{parts[2]}"
    return "".join(c for c in iso if c.isdigit())


def _ledger_master(name, parent="Suspense A/c", bank=False):
    """A compact but Tally-Prime-compatible LEDGER master block."""
    flags = (
        ("TAXCLASSIFICATIONNAME", ""),
        ("TAXTYPE", "Others"),
        ("LEDADDLALLOCTYPE", ""),
        ("GSTTYPE", ""),
        ("APPROPRIATEFOR", ""),
        ("SERVICECATEGORY", "Not Applicable"),
        ("ISBILLWISEON", "No"),
        ("ISCOSTCENTRESON", "No"),
        ("ISINTERESTON", "No"),
        ("ALLOWINMOBILE", "No"),
        ("ISDELETED", "No"),
        ("ISSECURITYONWHENENTERED", "No"),
        ("ASORIGINAL", "Yes"),
        ("ISCONDENSED", "No"),
        ("AFFECTSSTOCK", "No"),
        ("ISRATEINCLUSIVEVAT", "No"),
        ("ISGSTAPPLICABLE", "No"),
        ("ISTDSAPPLICABLE", "No"),
        ("ISTCSAPPLICABLE", "No"),
        ("ISFBTAPPLICABLE", "No"),
        ("ISCHEQUEPRINTINGENABLED", "Yes" if bank else "No"),
        ("ISEBANKINGENABLED", "Yes" if bank else "No"),
        ("ISBANKSTATUSAPP", "Yes" if bank else "No"),
        ("AUDITED", "No"),
    )
    body = "\n".join(f"        <{tag}>{escape(str(value))}</{tag}>" if value
                     else f"        <{tag}/>" for tag, value in flags)
    holder = (f"        <BANKACCHOLDERNAME>{escape(name)}</BANKACCHOLDERNAME>\n"
              if bank else "")
    return (f'{TALLY_MESSAGE}\n'
            f'    <LEDGER NAME="{escape(name)}" RESERVEDNAME="">\n'
            f'      <PARENT>{escape(parent)}</PARENT>\n'
            f'{holder}{body}\n'
            f'      <LANGUAGENAME.LIST/>\n'
            f'      <BANKALLOCATIONS.LIST/>\n'
            f'      <BILLALLOCATIONS.LIST/>\n'
            f'    </LEDGER>\n'
            f'   </TALLYMESSAGE>')


def _voucher(txn, bank_ledger):
    """Build one Tally Prime <VOUCHER> block for a transaction."""
    debit = txn.get("debit") or 0
    credit = txn.get("credit") or 0
    category = txn.get("category") or "Suspense / Unclassified"
    vtype = txn.get("voucher_type") or voucher_type_for(debit, credit, category)
    date = _tally_date(txn.get("date"))
    narration = escape(str(txn.get("narration") or ""))
    amount = debit if debit else credit
    bank = escape(bank_ledger)

    # Receipt: money in -> bank is deemed-positive, negative amount.
    # Payment / Contra: money out -> other ledger deemed-positive, negative.
    if vtype == "Receipt":
        bank_pos, bank_amt = "Yes", -amount
        other_pos, other_amt = "No", amount
    else:
        other_pos, other_amt = "Yes", -amount
        bank_pos, bank_amt = "No", amount

    return f"""   <TALLYMESSAGE xmlns:UDF="TallyUDF">
    <VOUCHER VCHTYPE="{vtype}" ACTION="Create" OBJVIEW="{PERSISTED_VIEW}">
      <DATE>{date}</DATE>
      <VOUCHERTYPENAME>{vtype}</VOUCHERTYPENAME>
      <NARRATION>{narration}</NARRATION>
      <PARTYLEDGERNAME>{bank}</PARTYLEDGERNAME>
      <CSTFORMISSUETYPE/>
      <CSTFORMRECVTYPE/>
      <FBTPAYMENTTYPE>Default</FBTPAYMENTTYPE>
      <PERSISTEDVIEW>{PERSISTED_VIEW}</PERSISTEDVIEW>
      <VCHGSTCLASS/>
      <DIFFACTUALQTY>No</DIFFACTUALQTY>
      <ISMSTFROMSYNC>No</ISMSTFROMSYNC>
      <ISDELETED>No</ISDELETED>
      <ISSECURITYONWHENENTERED>No</ISSECURITYONWHENENTERED>
      <ASORIGINAL>No</ASORIGINAL>
      <AUDITED>No</AUDITED>
      <FORJOBCOSTING>No</FORJOBCOSTING>
      <ISOPTIONAL>No</ISOPTIONAL>
      <EFFECTIVEDATE>{date}</EFFECTIVEDATE>
      <USEFOREXCISE>No</USEFOREXCISE>
      <USEFORINTEREST>No</USEFORINTEREST>
      <USEFORGAINLOSS>No</USEFORGAINLOSS>
      <USEFORGODOWNTRANSFER>No</USEFORGODOWNTRANSFER>
      <USEFORCOMPOUND>No</USEFORCOMPOUND>
      <ISONHOLD>No</ISONHOLD>
      <EXCISEOPENING>No</EXCISEOPENING>
      <ALLLEDGERENTRIES.LIST>
       <LEDGERNAME>{escape(category)}</LEDGERNAME>
       <ISDEEMEDPOSITIVE>{other_pos}</ISDEEMEDPOSITIVE>
       <ISPARTYLEDGER>No</ISPARTYLEDGER>
       <AMOUNT>{other_amt:.2f}</AMOUNT>
       <BANKALLOCATIONS.LIST/>
      </ALLLEDGERENTRIES.LIST>
      <ALLLEDGERENTRIES.LIST>
       <LEDGERNAME>{bank}</LEDGERNAME>
       <ISDEEMEDPOSITIVE>{bank_pos}</ISDEEMEDPOSITIVE>
       <ISPARTYLEDGER>Yes</ISPARTYLEDGER>
       <AMOUNT>{bank_amt:.2f}</AMOUNT>
       <BANKALLOCATIONS.LIST/>
      </ALLLEDGERENTRIES.LIST>
    </VOUCHER>
   </TALLYMESSAGE>"""


def generate_tally_xml(transactions, bank_ledger="Bank Account",
                       company="##SVCURRENTCOMPANY"):
    """Return a Tally Prime import XML string for `transactions`."""
    txns = list(transactions or [])
    categories = []
    for t in txns:
        cat = t.get("category") or "Suspense / Unclassified"
        if cat not in categories:
            categories.append(cat)

    masters = [_ledger_master(bank_ledger, parent="Bank Accounts", bank=True)]
    masters += [_ledger_master(cat, parent="Suspense A/c") for cat in categories]
    vouchers = "\n".join(_voucher(t, bank_ledger) for t in txns)

    return f"""<ENVELOPE>
 <HEADER>
  <TALLYREQUEST>Import Data</TALLYREQUEST>
 </HEADER>
 <BODY>
  <IMPORTDATA>
   <REQUESTDESC>
    <REPORTNAME>All Masters</REPORTNAME>
    <STATICVARIABLES>
     <SVOverwriteImpVch>Yes</SVOverwriteImpVch>
     <SVCURRENTCOMPANY>{escape(company)}</SVCURRENTCOMPANY>
    </STATICVARIABLES>
   </REQUESTDESC>
   <REQUESTDATA>
{chr(10).join(masters)}
{vouchers}
   </REQUESTDATA>
  </IMPORTDATA>
 </BODY>
</ENVELOPE>"""


def write_tally_xml(transactions, path, bank_ledger="Bank Account",
                    company="##SVCURRENTCOMPANY"):
    xml = generate_tally_xml(transactions, bank_ledger, company)
    with open(path, "w", encoding="utf-8") as f:
        f.write(xml)
    return path
