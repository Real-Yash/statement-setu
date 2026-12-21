"""StatementSetu -- bank statement -> XML / Excel.

UI-only redesign: minimal Midnight Blue. Parsing and export logic are unchanged.
"""

import os
import tempfile
import time

import gradio as gr

from categorize import categorize
from constants import CATEGORY_SET, SUSPENSE, voucher_type_for
from excel_export import write_excel
from extraction import extract, render_pdf_pages
from statement_xml import generate_statement_xml, write_statement_xml
from tally_export import write_tally_xml
from validate import reconcile

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, "samples")

SAMPLE_FILES = {
    "Sample 1 — digital PDF": os.path.join(SAMPLES, "sample_digital.pdf"),
    "Sample 2 — scanned image": os.path.join(SAMPLES, "sample_scan.png"),
}

TABLE_COLS = ["Date", "Narration", "Debit", "Credit", "Balance", "Category"]
TABLE_TYPES = ["str", "str", "number", "number", "number", "str"]

CSS = """
:root {
    --mb-bg: #080F1C;
    --mb-panel: #0D1728;
    --mb-card: #111E30;
    --mb-elevated: #17263A;
    --mb-accent: #3B82F6;
    --mb-accent-soft: #60A5FA;
    --mb-text: #E6EDF7;
    --mb-muted: #94A3B8;
    --mb-border: #25364D;
    --mb-success: #22C55E;
    --mb-error: #EF4444;
}

.gradio-container {
    --body-background-fill: #080F1C;
    --panel-background-fill: #0D1728;
    --card-background-fill: #111E30;
    --input-background-fill: #0D1728;
    --border-color-primary: #25364D;
    --text-color: #E6EDF7;
    --body-text-color: #E6EDF7;
    --primary-500-color: #3B82F6;
    --primary-400-color: #60A5FA;
    --color-accent: #3B82F6;
    background: #080F1C !important;
    background-image: none !important;
    color: #E6EDF7 !important;
    font-family: Inter, "SF Pro Text", -apple-system, BlinkMacSystemFont,
                 "Segoe UI", Roboto, sans-serif !important;
    font-size: 14px !important;
}

.gradio-container .gr-box,
.gradio-container .gr-panel,
.gradio-container .gr-group,
.gradio-container .gr-accordion {
    background: #111E30 !important;
    border: 1px solid #25364D !important;
    border-radius: 12px !important;
    box-shadow: none !important;
}

.gr-markdown, .gr-markdown p, .gr-markdown li {
    color: #94A3B8 !important;
    font-size: 13px !important;
    line-height: 1.6 !important;
}
.gr-markdown h1 {
    color: #E6EDF7 !important;
    font-size: 22px !important;
    font-weight: 650 !important;
    letter-spacing: -0.02em !important;
    margin: 0 !important;
}
.gr-markdown h3 {
    color: #E6EDF7 !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    letter-spacing: 0.08em !important;
    text-transform: uppercase !important;
    margin: 16px 0 8px 0 !important;
}
.gr-markdown strong { color: #E6EDF7 !important; }
.gr-markdown code {
    background: #17263A !important;
    border: 1px solid #25364D !important;
    border-radius: 6px !important;
    color: #60A5FA !important;
    padding: 1px 5px !important;
}

/* Buttons: one consistent, restrained style */
.gr-button {
    border-radius: 8px !important;
    box-shadow: none !important;
    font-size: 13px !important;
    font-weight: 600 !important;
    letter-spacing: 0.01em !important;
    min-height: 40px !important;
    padding: 8px 16px !important;
    transition: background 120ms ease, border-color 120ms ease !important;
}
.gr-button-primary {
    background: #3B82F6 !important;
    border: 1px solid #3B82F6 !important;
    color: #FFFFFF !important;
}
.gr-button-secondary {
    background: #17263A !important;
    border: 1px solid #25364D !important;
    color: #E6EDF7 !important;
}
.gr-button:hover { filter: brightness(1.12); }
.gr-button:focus-visible {
    outline: 2px solid #60A5FA !important;
    outline-offset: 2px !important;
}
.gr-button:disabled { opacity: 0.5 !important; }
.process-btn { min-height: 44px !important; }
.icon-btn {
    min-width: 40px !important;
    max-width: 40px !important;
    padding: 8px 0 !important;
    background: #111E30 !important;
    color: #94A3B8 !important;
}

/* Inputs */
.gr-radio, .gr-dropdown, .gr-textbox, .gr-text-input, .gr-code {
    background: #0D1728 !important;
    border: 1px solid #25364D !important;
    border-radius: 10px !important;
    color: #E6EDF7 !important;
}
.gr-radio label, .gr-dropdown label, .gr-textbox label, .gr-code label {
    color: #94A3B8 !important;
    font-size: 12px !important;
}
.gr-text-input input, .gr-text-input textarea, input, textarea {
    color: #E6EDF7 !important;
    background: transparent !important;
}
input::placeholder, textarea::placeholder { color: #64748B !important; }
.gr-radio label:hover, .gr-dropdown:hover, .gr-textbox:hover {
    border-color: #3B82F6 !important;
}
.gr-radio input:focus-visible, input:focus-visible, textarea:focus-visible {
    outline: 2px solid #60A5FA !important;
    outline-offset: 1px !important;
}

/* Upload dropzone */
.upload-zone {
    border: 1px dashed #3B82F6 !important;
    border-radius: 12px !important;
    background: #0D1728 !important;
    padding: 24px !important;
}
.upload-zone:hover { background: #111E30 !important; border-color: #60A5FA !important; }
.upload-zone .gr-button {
    background: #3B82F6 !important;
    border: 1px solid #3B82F6 !important;
    color: #FFFFFF !important;
}

/* Workspace: PDF + table */
.workspace { gap: 16px !important; }
.gr-gallery {
    background: #0D1728 !important;
    border: 1px solid #25364D !important;
    border-radius: 10px !important;
}
.gr-dataframe,
[data-testid="dataframe"] {
    background: #0D1728 !important;
    border: 1px solid #25364D !important;
    border-radius: 10px !important;
    overflow: auto !important;
}
.gr-dataframe table, [data-testid="dataframe"] table {
    border-collapse: collapse !important;
    width: max-content !important;
    min-width: 100% !important;
}
.gr-dataframe th, [data-testid="dataframe"] th {
    background: #17263A !important;
    color: #E6EDF7 !important;
    border-bottom: 1px solid #25364D !important;
    font-size: 12px !important;
    font-weight: 600 !important;
    letter-spacing: 0.02em !important;
    padding: 10px 12px !important;
    white-space: nowrap !important;
}
.gr-dataframe td, [data-testid="dataframe"] td {
    color: #E6EDF7 !important;
    border-bottom: 1px solid #1B2A3E !important;
    font-size: 12px !important;
    padding: 8px 12px !important;
}
.gr-dataframe tbody tr:hover td, [data-testid="dataframe"] tbody tr:hover td {
    background: #17263A !important;
}
.gr-code, [data-testid="code"] {
    background: #0D1728 !important;
    border: 1px solid #25364D !important;
    border-radius: 10px !important;
    color: #E6EDF7 !important;
}
.gr-accordion > .gr-box { background: #111E30 !important; }

/* Status */
.status-ok { color: #22C55E !important; }
.status-error { color: #EF4444 !important; }

@media (max-width: 900px) {
    .workspace { flex-direction: column !important; }
    .app-header { flex-direction: column !important; }
}
"""


# --------------------------------------------------------------------------- #
# Helpers
# --------------------------------------------------------------------------- #
def _empty(message):
    return None, None, message, {}, [], ""


def _short_banner(text):
    return (text.replace(" rows reconciled against printed balances", "")
                .replace(" rows reconciled", "")
                .replace(" (flagged below)", ""))


def _xml(transactions, meta):
    account = {"number": meta["account"]} if meta.get("account") else {}
    return generate_statement_xml(transactions, meta=meta, account=account)


def _number(value):
    if value in (None, ""):
        return None
    try:
        v = float(str(value).replace(",", "").strip())
    except (ValueError, TypeError):
        return None
    if v != v:  # NaN from pandas numeric columns
        return None
    return v or None


def _merge_table(transactions, df):
    """Merge edited table cells back into the transaction dicts."""
    if df is None or not transactions:
        return transactions
    rows = df.values.tolist() if hasattr(df, "values") else df
    cols = list(df.columns) if hasattr(df, "columns") else TABLE_COLS
    idx = {name: cols.index(name) for name in TABLE_COLS if name in cols}

    def cell(row, name):
        i = idx.get(name)
        return row[i] if i is not None and i < len(row) else None

    for t, row in zip(transactions, rows):
        if cell(row, "Date") not in (None, ""):
            t["date"] = str(cell(row, "Date")).strip()
        t["narration"] = str(cell(row, "Narration") or "")
        t["debit"] = _number(cell(row, "Debit"))
        t["credit"] = _number(cell(row, "Credit"))
        t["balance"] = _number(cell(row, "Balance"))
        cat = str(cell(row, "Category") or "").strip()
        t["category"] = cat if cat in CATEGORY_SET else SUSPENSE
        t["flags"] = []
        t["voucher_type"] = voucher_type_for(t["debit"], t["credit"], t["category"])
    reconcile(transactions)
    return transactions


def _table(transactions):
    import pandas as pd
    return pd.DataFrame(
        [[t.get("date", ""), t.get("narration", ""), t.get("debit"),
          t.get("credit"), t.get("balance"), t.get("category", "")]
         for t in transactions], columns=TABLE_COLS)


def show_file_info(path):
    """Display the selected file's name and size (presentation only)."""
    if not path:
        return ""
    try:
        size = os.path.getsize(path)
        label = f"{size / 1024:.0f} KB" if size < 1024 * 1024 else f"{size / 1048576:.1f} MB"
    except OSError:
        label = "unknown size"
    return f"**Selected:** `{os.path.basename(path)}` · {label}"


# --------------------------------------------------------------------------- #
# Pipeline (unchanged)
# --------------------------------------------------------------------------- #
def process_file(file_path, sample_label, password_toggle, pdf_password="",
                 progress=gr.Progress()):
    wants_password = str(password_toggle).strip().lower() == "yes"
    password = ((pdf_password or "").strip() or None) if wants_password else None

    if not file_path:
        file_path = SAMPLE_FILES.get(sample_label)
    if not file_path:
        return _empty("Upload a PDF or pick a sample.")
    if not os.path.exists(file_path):
        return _empty(f"❌ File not found: {file_path}")

    t0 = time.time()
    progress(0.1, desc="Extracting…")
    try:
        transactions, meta = extract(file_path, password=password)
    except Exception as e:
        msg = str(e)
        if "password" in msg.lower() or "decrypt" in msg.lower():
            msg += " — select **Yes** and enter the password."
        return _empty(f"❌ {msg}")

    if not transactions:
        return _empty("❌ No transactions found.")

    progress(0.5, desc="Reconciling…")
    banner = reconcile(transactions)["banner"]
    progress(0.8, desc="Categorizing…")
    transactions, _ = categorize(transactions, use_model=True)

    try:
        pages = render_pdf_pages(file_path, password=password)
    except Exception:
        pages = []

    status = (f"**{len(transactions)} txns** · {_short_banner(banner)} · "
              f"{meta.get('bank', 'Unknown')} · {time.time() - t0:.1f}s")
    return (transactions, _table(transactions), status, meta, pages,
            _xml(transactions, meta))


def apply_table_edits(transactions, df, meta):
    if not transactions:
        raise gr.Error("Process a statement first.")
    transactions = _merge_table(transactions, df)
    banner = reconcile(transactions)["banner"]
    return (transactions, _table(transactions),
            f"✅ Applied · {_short_banner(banner)}", _xml(transactions, meta))


# --------------------------------------------------------------------------- #
# Exports (logic unchanged; only adds a status message for the UI)
# --------------------------------------------------------------------------- #
def save_statement_xml(transactions, df, meta):
    if not transactions:
        raise gr.Error("Process a statement first.")
    transactions = _merge_table(transactions, df)
    out = os.path.join(tempfile.gettempdir(), "statementsetu_statement.xml")
    write_statement_xml(transactions, out, meta=meta,
                        account={"number": meta.get("account", "")})
    return out, f"✅ Statement XML exported ({len(transactions)} transactions)."


def save_excel(transactions, df):
    if not transactions:
        raise gr.Error("Process a statement first.")
    out = os.path.join(tempfile.gettempdir(), "statementsetu_export.xlsx")
    write_excel(_merge_table(transactions, df), out)
    return out, f"✅ Excel exported ({len(transactions)} transactions)."


def save_tally_xml(transactions, df):
    if not transactions:
        raise gr.Error("Process a statement first.")
    out = os.path.join(tempfile.gettempdir(), "statementsetu_tally.xml")
    write_tally_xml(_merge_table(transactions, df), out)
    return out, f"✅ Tally XML exported ({len(transactions)} transactions)."


# --------------------------------------------------------------------------- #
# UI
# --------------------------------------------------------------------------- #
INFO_TEXT = (
    "1. Upload a digital bank-statement PDF (or pick a sample). "
    "2. Click **Extract → compare**. "
    "3. Check the table against the PDF on the left; edit any cell and click "
    "**Apply changes** to refresh the check and the XML. "
    "4. Download XML, Excel or Tally XML. Downloads always use the latest "
    "table values."
)
SETTINGS_TEXT = (
    "**Password protected? Yes** reveals the password field for encrypted "
    "PDFs. The sample dropdown loads a built-in demo statement. Bank name, "
    "account number and statement period are detected from the PDF header."
)


def build_ui():
    with gr.Blocks(title="StatementSetu") as demo:
        txns_state = gr.State([])
        meta_state = gr.State({})
        settings_open = gr.State(False)
        info_open = gr.State(False)

        # Header -----------------------------------------------------------
        with gr.Row(elem_classes=["app-header"]):
            with gr.Column(scale=10):
                gr.Markdown("# StatementSetu")
                gr.Markdown("Bank statement → verified XML / Excel. Compare, correct, export.")
            with gr.Column(scale=1, min_width=96):
                with gr.Row():
                    settings_btn = gr.Button("⚙", size="sm",
                                             elem_classes=["icon-btn"])
                    info_btn = gr.Button("ℹ", size="sm",
                                         elem_classes=["icon-btn"])
        settings_panel = gr.Markdown(SETTINGS_TEXT, visible=False)
        info_panel = gr.Markdown(INFO_TEXT, visible=False)

        # Upload ------------------------------------------------------------
        gr.Markdown("### Upload")
        with gr.Row():
            with gr.Column(scale=2):
                file_in = gr.UploadButton(
                    label="📄 Choose PDF", file_types=[".pdf", ".png", ".jpg", ".jpeg"],
                    type="filepath", file_count="single", size="lg",
                    elem_classes=["upload-zone"])
            with gr.Column(scale=2, elem_classes=["options-row"]):
                password_toggle = gr.Radio(
                    ["No", "Yes"], value="No", label="Password protected?")
                pdf_password = gr.Textbox(
                    label="PDF password", type="password", visible=False)
                sample_dd = gr.Dropdown(list(SAMPLE_FILES.keys()),
                                        label="Or try a sample", value=None)
        file_info = gr.Markdown("")

        # Process ------------------------------------------------------------
        process_btn = gr.Button("Extract → compare", variant="primary",
                                size="lg", elem_classes=["process-btn"])
        status = gr.Markdown("")

        # Workspace ----------------------------------------------------------
        gr.Markdown("### Compare & correct")
        gr.Markdown("Check each table row against the PDF. Edit a cell to correct it.")
        with gr.Row(equal_height=False, elem_classes=["workspace"]):
            with gr.Column(scale=1, min_width=380):
                gr.Markdown("**📄 Original PDF**")
                pdf_view = gr.Gallery(label="PDF pages", columns=1, height=600,
                                      object_fit="contain")
            with gr.Column(scale=1, min_width=380):
                gr.Markdown("**🧾 Extracted data** — editable")
                table = gr.Dataframe(
                    headers=TABLE_COLS, datatype=TABLE_TYPES, interactive=True,
                    wrap=False, max_height=560, show_label=False)
                with gr.Row():
                    apply_btn = gr.Button("Apply changes", variant="primary", size="sm")
                    gr.Markdown("*Refreshes the check above and the XML below.*")
                with gr.Accordion("Show generated XML", open=False):
                    xml_view = gr.Code(label="", language="html", lines=24,
                                       max_lines=40, wrap_lines=True)

        # Export -------------------------------------------------------------
        gr.Markdown("### Export")
        gr.Markdown("Downloads use the latest table values.")
        with gr.Row():
            xml_btn = gr.Button("⬇️ Statement XML", variant="primary")
            xlsx_btn = gr.Button("⬇️ Excel (.xlsx)", variant="secondary")
            tally_btn = gr.Button("⬇️ Tally XML", variant="secondary")
        with gr.Row():
            xml_out = gr.File(label="Statement XML")
            xlsx_out = gr.File(label="Excel")
            tally_out = gr.File(label="Tally XML")
        export_status = gr.Markdown("")

        # Wiring -------------------------------------------------------------
        def toggle(value):
            new = not value
            return gr.update(visible=new), new

        settings_btn.click(toggle, inputs=settings_open,
                           outputs=[settings_panel, settings_open])
        info_btn.click(toggle, inputs=info_open,
                       outputs=[info_panel, info_open])

        password_toggle.change(
            lambda v: gr.update(visible=v == "Yes"),
            inputs=password_toggle, outputs=pdf_password)
        file_in.upload(show_file_info, inputs=file_in, outputs=file_info)

        process_btn.click(
            process_file,
            inputs=[file_in, sample_dd, password_toggle, pdf_password],
            outputs=[txns_state, table, status, meta_state, pdf_view, xml_view])
        apply_btn.click(
            apply_table_edits,
            inputs=[txns_state, table, meta_state],
            outputs=[txns_state, table, status, xml_view])

        xml_btn.click(save_statement_xml,
                      inputs=[txns_state, table, meta_state],
                      outputs=[xml_out, export_status])
        xlsx_btn.click(save_excel,
                       inputs=[txns_state, table],
                       outputs=[xlsx_out, export_status])
        tally_btn.click(save_tally_xml,
                        inputs=[txns_state, table],
                        outputs=[tally_out, export_status])

    return demo


demo = build_ui()

if __name__ == "__main__":
    demo.launch(theme=gr.themes.Base(), css=CSS)
