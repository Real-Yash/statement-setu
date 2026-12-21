"""StatementSetu HTTP API.

Small REST wrapper around the existing pipeline so the converter can be driven
from curl / CLI / scripts without the Gradio or browser UI.

Run:
    uvicorn api:app --host 127.0.0.1 --port 8010

Endpoints:
    GET  /health        -> service status
    POST /convert       -> ZIP with statement.xml, tally.xml, statement.xlsx,
                           transactions.json, summary.json
    POST /convert/json  -> same data as JSON (xlsx as base64)
"""

import base64
import io
import json
import os
import tempfile
import zipfile

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse

from categorize import categorize
from constants import CATEGORY_SET, SUSPENSE, voucher_type_for
from excel_export import write_excel
from extraction import extract
from statement_xml import generate_statement_xml
from tally_export import generate_tally_xml
from validate import reconcile, summary_stats

app = FastAPI(title="StatementSetu API", version="1.0.0",
              description="Bank statement PDF -> XML / Excel, headless.")

ALLOWED_EXT = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tiff"}
MAX_BYTES = 25 * 1024 * 1024


def run_conversion(data: bytes, filename: str, password=None, use_model=False):
    """Run the pipeline on in-memory file bytes. Returns a result dict."""
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in ALLOWED_EXT:
        raise HTTPException(400, f"Unsupported file type: {ext or '(none)'}")
    if not data:
        raise HTTPException(400, "Empty upload.")
    if len(data) > MAX_BYTES:
        raise HTTPException(413, f"File too large (max {MAX_BYTES // 1048576} MB).")

    password = (password or "").strip() or None
    handle = tempfile.NamedTemporaryFile(suffix=ext, delete=False)
    try:
        handle.write(data)
        handle.close()
        try:
            transactions, meta = extract(handle.name, password=password)
        except Exception as exc:
            msg = str(exc)
            if ("password" in msg.lower() or "decrypt" in msg.lower()
                    or "encrypt" in msg.lower()):
                raise HTTPException(400, "PDF is password protected or the password is wrong.")
            if "scan" in msg.lower() or "vision" in msg.lower():
                raise HTTPException(422, "Scanned PDF needs the vision path; use a digital PDF.")
            raise HTTPException(422, f"Extraction failed: {msg.splitlines()[0]}")
        if not transactions:
            raise HTTPException(422, "No transactions found.")

        banner = reconcile(transactions)["banner"]
        transactions, cat_stats = categorize(transactions, use_model=use_model)

        xml = generate_statement_xml(transactions, meta=meta)
        tally = generate_tally_xml(transactions)
        xlsx_path = handle.name + ".xlsx"
        write_excel(transactions, xlsx_path)
        with open(xlsx_path, "rb") as f:
            xlsx_bytes = f.read()
        os.unlink(xlsx_path)

        for t in transactions:
            cat = t.get("category")
            t["category"] = cat if cat in CATEGORY_SET else SUSPENSE
            t["voucher_type"] = voucher_type_for(
                t.get("debit"), t.get("credit"), t["category"])

        return {
            "source": os.path.basename(filename or "upload"),
            "meta": meta,
            "summary": summary_stats(transactions),
            "banner": banner,
            "categorization": cat_stats,
            "transactions": transactions,
            "statement_xml": xml,
            "tally_xml": tally,
            "xlsx_bytes": xlsx_bytes,
        }
    finally:
        if os.path.exists(handle.name):
            os.unlink(handle.name)


def build_zip(result):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("statement.xml", result["statement_xml"])
        z.writestr("tally.xml", result["tally_xml"])
        z.writestr("statement.xlsx", result["xlsx_bytes"])
        z.writestr("transactions.json", json.dumps(
            result["transactions"], indent=2, ensure_ascii=False))
        z.writestr("summary.json", json.dumps({
            "source": result["source"],
            "meta": result["meta"],
            "summary": result["summary"],
            "banner": result["banner"],
            "categorization": result["categorization"],
        }, indent=2, ensure_ascii=False))
    buf.seek(0)
    return buf.getvalue()


@app.get("/health")
def health():
    return {"status": "ok", "service": "statementsetu", "version": app.version}


@app.post("/convert")
async def convert(
    file: UploadFile = File(...),
    password: str = Form(""),
    use_model: bool = Form(False),
):
    data = await file.read()
    result = run_conversion(data, file.filename or "", password, use_model)
    archive = build_zip(result)
    return StreamingResponse(
        io.BytesIO(archive),
        media_type="application/zip",
        headers={"Content-Disposition":
                 f'attachment; filename="{result["source"]}.converted.zip"'},
    )


@app.post("/convert/json")
async def convert_json(
    file: UploadFile = File(...),
    password: str = Form(""),
    use_model: bool = Form(False),
):
    data = await file.read()
    result = run_conversion(data, file.filename or "", password, use_model)
    payload = {k: v for k, v in result.items() if k != "xlsx_bytes"}
    payload["xlsx_base64"] = base64.b64encode(result["xlsx_bytes"]).decode("ascii")
    return payload
