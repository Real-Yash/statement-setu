# Indian bank statement formats — research notes

Compiled from public sample statements and converter documentation. **These are
observed layouts, not bank-published specifications** — banks change formats by
product and year. Always verify extracted rows against the source PDF.

## Observed column layouts

### State Bank of India (SBI)
```
Txn Date | Value Date | Description | Ref No./Cheque No. | Debit | Credit | Balance
```
Variants: an extra **Branch Code** column between reference and amounts;
`Description` wraps over 2–3 lines; amounts printed as `118.00 DR` / `164211.00 CR`;
dates `DD-MM-YYYY` or `1 Jan 2021`; sometimes `Txn Date`, `Value Date` both present.

### HDFC Bank
```
Date | Narration | Chq./Ref.No. | Value Dt | Withdrawal Amt. | Deposit Amt. | Closing Balance
```
Variants: newer e-statements use a **single amount column** with direction inferred
from the change in closing balance; dates `DD/MM/YYYY` or `DD/MM/YY`; long UPI/NEFT
narrations wrap; statement ends with a `STATEMENT SUMMARY` block (not transactions).

### ICICI Bank
```
S No | Value Date | Transaction Date | Cheque Number | Transaction Remarks |
Withdrawal Amount (INR) | Deposit Amount (INR) | Balance (INR)
```
Variants: older retail `DATE | MODE | PARTICULARS`; one savings layout prints
**Deposits before Withdrawals**; `B/F` opening-balance row; empty cheque column
must stay empty (naive parsers shift all columns); UPI/NEFT remarks wrap above and
below the amount line; corporate dates `01-Jul-2026`, retail `DD.MM.YYYY`.

### Axis Bank
```
Tran Date | Chq No | Particulars | Debit | Credit | Balance | Init. Br
```
Variants: **single `Amount(INR)` + separate `DR/CR` flag** (direction lives in the
flag); particulars wrap **upward** (narration lines above the date/amount line);
no header repeat on later pages; overdraft balances stay negative; `Init. Br`
branch column must be ignored; dates `DD-MM-YYYY`; e-statements are often
password-protected.

### Kotak Mahindra Bank
```
Date | Narration | Chq/Ref No | Withdrawal (Dr) | Deposit (Cr) | Balance
```
Variants: newer statements add a leading `#` serial column and use
`01-Apr-23` dates; balances carry `(Cr)`/`(Dr)` suffixes; `Statement Summary`
block at the end; long UPI narrations wrap.

### Punjab National Bank (PNB)
```
Sl. No. | Date | Narration/Particulars | Chq./Ref. No. | Debit | Credit | Balance
```
Variants: legacy OBC/United Bank layouts lack `Sl. No.`; balances carry `Cr`/`Dr`
suffixes (Dr = overdrawn, should be negative); some layouts print amounts before
narration; older PDFs are scanned images; e-statements password-protected with
the 16-digit account number or DOB (`DDMMYYYY`).

### Jalgaon Janata/Janta Sahakari Bank (observed in a real statement)
```
Date | Scroll No | Particulars | Chq Ref | Debit | Credit | Balance | Br.
```
`Balance` carries a `Cr` suffix; a final `Total Debit/Credit` row is not a
transaction. IFSC prefix `JJSB0`. Password appears in the filename
(`... Pass <password>.PDF`).

## Common patterns across banks

- **Money out / money in** may be called `Debit/Credit`, `Withdrawal/Deposit`,
  `Withdrawal Amt./Deposit Amt.`, `Dr/Cr`, or `Amount + DR/CR flag`.
- **Running balance** is nearly always printed; our reconciliation check uses it.
- **Opening/Closing balance**, `B/F`, `TOTAL`, and `STATEMENT SUMMARY` rows are not
  transactions and must be skipped.
- **Wrapped narrations** are universal; a continuation line has no date/amount.
- **Extra non-financial columns** (`Value Date`, `Chq/Ref`, `Init. Br`, `Sl No`)
  must not shift the amount mapping.

## Coverage in this repo

| Bank / layout | Current parser | Gap |
|---|---|---|
| SBI 7-column table | Works (header mapping) | `DR`/`CR` suffixes parsed as unsigned; extra Branch Code may need a synonym |
| HDFC classic 7-column | Works | Wrapped narration stitching |
| HDFC single-amount | Partial | Direction inferred from balance not implemented |
| ICICI detailed | Works if header present | Leading `S No` breaks positional fallback; wrapped remarks; deposits-first variant |
| Axis split Debit/Credit | Works | `Init. Br` ignored correctly; upward wrapping not stitched |
| Axis Amount + DR/CR | Works (new) | — |
| Kotak standard | Works | `(Cr)`/`(Dr)` balance sign not preserved |
| PNB standard | Works if header present | `Dr` balance sign |
| Scanned / photographed | Gradio vision path only | Not available in browser build |

## Already implemented (from this research)

- IFSC-prefix bank detection: `SBIN0`, `UTIB0`, `HDFC0`, `ICIC0`, `KKBK0`,
  `PUNB0`, `BARB0`, `CNRB0`, `UBIN0`, `IDIB0`, `IDFB0`, etc. Detection looks
  only **above** the transaction table so a `NEFT-HDFC...` narration cannot
  mislabel an SBI statement.
- Broader header vocabulary: serial/branch columns marked `ignore`, `Dr/Cr`
  flag columns, single `Amount` columns, `Value Date`, `Paid In/Out`,
  `Receipts/Payments`, `Chq Ref No`, `UTR`, `Tran ID`.
- Single unsigned amount + `DR`/`CR` flag (or `CR`/`DR` suffix on the amount)
  now maps to the correct debit/credit side.

## Modes still to add

1. `text` — borderless statements: reconstruct rows from text positions.
2. `ocr` — scanned/image statements (vision model, GPU).
3. Balance-inference — single-amount statements with no direction flag and no
   suffix (newer HDFC): infer side from the change in closing balance.

Plus cross-cutting fixes: continuation-line stitching and signed balance
handling for `Dr`/`(Dr)` suffixes.
