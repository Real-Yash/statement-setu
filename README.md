---
title: StatementSetu
emoji: 🧾
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.18.0
python_version: "3.12.12"
app_file: app.py
pinned: false
license: mit
tags:
  - backyard-ai
  - build-small-hackathon
  - openbmb
  - minicpm
  - minicpm-v
  - accounting
  - tally
  - india
  - document-ai
  - track:backyard
  - sponsor:openbmb
  - achievement:offgrid
  - achievement:llama
short_description: Bank statements to Tally vouchers in minutes
---

# 🧾 StatementSetu — Bank Statement → Tally for CA firms

**Track:** Backyard AI · **Sponsor prize target:** OpenBMB MiniCPM

Small Chartered Accountant (CA) firms in India manually re-type client bank
statements into Tally accounting software — a 2-hour job per statement.
**StatementSetu** turns an uploaded bank statement (PDF or photo) into
categorized, balance-reconciled, editable accounting entries and exports a
bank-agnostic **Statement XML** (the primary XML output) plus a
**Tally-importable XML** and an **Excel** file. The 2-hour job becomes ~5 minutes.

> Built for **Anil, a CA in Kanpur 🇮🇳** — a real person with a real, boring,
> error-prone task. (Backyard AI track.)

---

## Why this is trustworthy: the math checks itself ✅

The single most differentiating decision in this project is **running-balance
reconciliation**. For every consecutive pair of rows we recompute the expected
balance:

```
expected_balance[i] = balance[i-1] − debit[i] + credit[i]
```

(The sign convention is auto-detected from the first rows — some banks print it
inverted.) If `|expected − printed| > 0.01`, both rows are flagged for review.
The UI shows a banner like **"✅ 39/39 rows reconciled against printed
balances"**. This converts *"the AI might hallucinate"* into *"the arithmetic
verifies itself"* — exactly what wins a CA's trust.

We also validate: dates parse and are monotonically non-decreasing, each row has
exactly one of debit/credit, and the category is always from a fixed closed set.

---

## Models — OpenBMB MiniCPM-first

| Job | Model | Params | Fallback |
|---|---|---|---|
| Vision extraction (scans/photos) | `openbmb/MiniCPM-V-4.6` | ~8B | `Qwen/Qwen2.5-VL-7B-Instruct` |
| Text categorization | `openbmb/MiniCPM3-4B` | ~4B | `Qwen/Qwen3-4B-Instruct` |

**MiniCPM-V-4.6 (8B) + MiniCPM3-4B (4B) = 12B total — well under the 32B cap ✅**

> MiniCPM-V-4.6 is the newest MiniCPM-V and is transformers-native (standard
> `AutoModelForImageTextToText` API), so it loads cleanly on current
> `transformers` — unlike the older 2_6 which needed a custom `.chat()` method.

- Digital PDFs use **no model at all** (pdfplumber text-layer extraction) — free, fast, zero GPU.
- A **rules layer** classifies the obvious majority of transactions *before* any
  model call, cutting GPU time ~60%. On the bundled digital sample it classifies
  **40/40** transactions with **zero** GPU.
- Only rule-misses go to the MiniCPM text model, batched 20 per call.
- Vision extraction runs inside a single `@spaces.GPU` call per document (pages
  looped *inside* the call) to avoid repeated cold starts and quota burn.

Anything the model is unsure about (< 0.5 confidence) or any off-list category is
forced to **`Suspense / Unclassified`** — the tool says "I don't know" rather
than being confidently wrong.

---

## How it works (pipeline)

```
Upload (PDF/JPG/PNG)
  → Extraction      : pdfplumber (digital) OR MiniCPM-V (scan/photo)
  → Validation      : running-balance reconciliation + date/amount checks
  → Categorization  : rules layer first, MiniCPM text model for the rest
  → Review UI       : editable table; fix any category in seconds
  → Export          : Statement XML + Tally XML (beta) + Excel (.xlsx) + stats
```

### Statement XML (primary output)

A clean, bank-agnostic XML — one `<Transaction>` per row (`Date`, `Narration`,
`Debit`, `Credit`, `Balance`, `Category`, `Confidence`, `Flags`) wrapped in
`<Source>`, `<Account>` and `<Summary>` elements. All values are escaped by
ElementTree, so it is always well-formed. It can be validated against a schema
or transformed with XSLT. Optional **Account holder / label** and **Account
number** fields in Step 1 are written to `<Account>`; the bank name, account
number and statement period are auto-detected from the PDF header when present.

### Multi-bank support

Digital PDFs from different banks use different column names and orders. The
extractor detects the issuing bank from the statement header and builds a
**header-driven column map**, so all of these work:

- `Date | Narration | Ref No | Debit | Credit | Balance`
- `Txn Date | Particulars | Withdrawal | Deposit | Closing Balance`
- `Value Date | Description | Dr | Cr | Balance | Ref`
- `DATE | PARTICULARS | DEBIT AMOUNT | CREDIT AMOUNT | BALANCE`

Statements with no recognizable header fall back to the legacy fixed column
order. Drop real demo statements into the upload box to verify a specific
bank's layout; add its header synsets to `COLUMN_SYNONYMS` in `extraction.py`
if it uses unusual labels.

## Run locally

```bash
pip install -r requirements.txt
python samples/generate_samples.py   # builds the bundled sample statements
python app.py                        # open the printed local URL
```

Then pick **Sample 1 (digital PDF)** and click **Process** — no upload needed.

### UI

Minimal Midnight Blue theme (Linear/Raycast-inspired): `#080F1C` background,
blue accents, thin borders, no gradients or glows. Compact header with ⚙ / ℹ
panels, a drag-and-drop **Choose PDF** uploader with filename + size, a locked/
unlocked toggle, a two-column **PDF | extracted data** workspace, and three
export buttons with XML as the primary action.

The page labels each step itself: **1 · Upload** (drop a PDF, answer
**Password protected?** — the password box appears only on Yes, or pick a
sample), **2 · Compare & correct** (**Original PDF** on the left, editable
**Extracted data** table on the right — fix a cell and click **Apply changes**;
raw XML is in the **Show generated XML** panel), and **3 · Download**
(Statement XML, Excel, Tally XML — always from the latest table values).

## Browser-only build (no backend)

`web/` is a fully client-side version: the same parsing, validation and export
modules run inside **Pyodide** (Python compiled to WebAssembly). The PDF never
leaves the browser.

```bash
cd web
python -m http.server 8000      # then open http://localhost:8000
```

- First load downloads the Pyodide runtime and a few pure-Python wheels
  (`pdfminer.six`, `openpyxl`) from jsDelivr; later loads are cached.
- The browser build supports **digital/text PDFs** and uses the deterministic
  rules layer for categorization. Scanned statements and the MiniCPM vision/
  text models are not available offline — use the Gradio app for those.
- After changing any core module, run `python web/sync.py` to refresh the
  copies in `web/python/` used by the static build.

**Deploy:** `.github/workflows/deploy-pages.yml` publishes `web/` to GitHub
Pages on every push to `main` (set Pages source to **GitHub Actions** once in
repo settings). Any static host works too — e.g. connect the repo to
**Cloudflare Pages** with build command empty and output directory `web`.

## REST API + CLI

A headless wrapper around the same pipeline, useful for scripts and CLI testing:

```bash
uvicorn api:app --host 127.0.0.1 --port 8010
```

- `GET /health` — status check.
- `POST /convert` — upload a PDF/JPG/PNG (`file`, optional `password` and
  `use_model`). Returns a ZIP containing `statement.xml`, `tally.xml`,
  `statement.xlsx`, `transactions.json` and `summary.json`.
- `POST /convert/json` — same result as JSON (`xlsx_base64` for the workbook).

Test it from the CLI:

```bash
python cli.py --sample                       # bundled sample -> ./converted/
python cli.py --file statement.pdf --password secret --out ./result
python cli.py --sample --json                # use /convert/json
```

Or with curl:

```bash
curl -F "file=@statement.pdf" http://127.0.0.1:8010/convert -o out.zip
```

## Tests

```bash
pytest
```

42 deterministic tests cover extraction (40/40 exact match vs ground truth),
balance reconciliation (incl. corrupted-row detection), multi-format date
parsing, the rules layer, the closed-set guarantee, well-formed balanced Tally
XML, and the Excel export. Vision-extraction accuracy is checked manually against
the noisy scan fixture (record the number here, e.g. *"38/40 rows correct on the
noisy scan"*).

## Project layout

```
app.py              Gradio UI + orchestration
extraction.py       pdfplumber path + MiniCPM-V vision path
categorize.py       rules dict + MiniCPM text-model batch call
validate.py         balance reconciliation + date/amount checks
statement_xml.py    bank-agnostic Statement XML export (primary output)
tally_export.py     Tally import XML generation
excel_export.py     openpyxl .xlsx export
constants.py        closed ledger-category list + helpers
samples/            generator + bundled sample statements + ground-truth JSON
tests/test_pipeline.py
```

## Tally import

In Tally: **Gateway of Tally → Import Data → Vouchers**, select the `.xml`.
Tally's XML sign conventions are notoriously fiddly, so the XML is labelled
**beta**; the **Excel export is the zero-risk path** and also works with common
Excel-to-Tally utilities.

## Privacy

No real bank data is used. The bundled samples are synthetic (generated by
`samples/generate_samples.py`). The Space stores nothing — no DB, no auth, no
persistence.

---

## Submission links

- 🤗 **Live Space:** https://huggingface.co/spaces/build-small-hackathon/statementsetu
- 🎥 **Demo video:** https://drive.google.com/file/d/1BWeGu5ilzGpJjMojouWZ01ZIZ8eha4wL/view?usp=sharing
- 📣 **Social post (LinkedIn):** https://www.linkedin.com/posts/aman-maurya-2a394924b_buildsmallhackathon-minicpm-openbmb-ugcPost-7472064492315762689-kAC3/
