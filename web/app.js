/* StatementSetu browser app.
 * Page 1: upload + password. Page 2: PDF vs table comparison + downloads.
 * All parsing/exporting happens in Pyodide; this file is only the UI layer.
 */

const PYODIDE_URL = "https://cdn.jsdelivr.net/pyodide/v314.0.8/full/";
const MODULES = [
  "constants.py", "validate.py", "categorize.py", "extraction.py",
  "statement_xml.py", "excel_export.py", "tally_export.py",
];

const state = {
  py: null, ready: false, file: null, bytes: null, fileName: "",
  txns: [], meta: {}, xml: "", tally: "", categories: [], previewUrl: null,
  account: { name: "", number: "" },
};

const $ = (id) => document.getElementById(id);

function setUploadStatus(text, kind = "") {
  const el = $("uploadStatus");
  el.textContent = text;
  el.className = "status" + (kind ? " " + kind : "");
}

function setResultStatus(text, kind = "") {
  const el = $("resultStatus");
  el.textContent = text;
  el.className = "status" + (kind ? " " + kind : "");
}

function setExportStatus(text, kind = "") {
  const el = $("exportStatus");
  el.textContent = text;
  el.className = "status" + (kind ? " " + kind : "");
}

function showPage(name) {
  $("uploadPage").hidden = name !== "upload";
  $("resultPage").hidden = name !== "result";
  if (name === "upload") setUploadStatus(state.ready ? "Ready — choose a statement." : "Loading engine…",
                                          state.ready ? "ok" : "");
}

const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => (
  { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
));

function shortBanner(text) {
  return String(text || "")
    .replace(" rows reconciled against printed balances", "")
    .replace(" rows reconciled", "")
    .replace(" (flagged below)", "");
}

function looksEncrypted(bytes) {
  const head = bytes.subarray(0, Math.min(bytes.length, 200000));
  return /\/Encrypt\b/.test(new TextDecoder("latin1").decode(head));
}

function revealPassword(message) {
  document.querySelector('input[name="locked"][value="yes"]').checked = true;
  $("passwordField").hidden = false;
  $("password").focus();
  setUploadStatus(message, "error");
}

function enable(ready) {
  for (const id of ["applyBtn", "xmlBtn", "xlsxBtn", "tallyBtn"]) {
    $(id).disabled = !ready;
  }
}

function showFile(name, bytes) {
  const kb = bytes < 1048576 ? `${Math.round(bytes / 1024)} KB`
                             : `${(bytes / 1048576).toFixed(1)} MB`;
  $("fileInfo").innerHTML = `<strong>${esc(name)}</strong> · ${kb}`;
}

/* ------------------------------------------------------------------ engine */
async function init() {
  try {
    setUploadStatus("Loading Python engine…");
    const py = await loadPyodide({ indexURL: PYODIDE_URL });
    state.py = py;

    setUploadStatus("Installing PDF libraries (first load only)…");
    await py.loadPackage(["micropip"]);
    await py.runPythonAsync(`
import micropip
await micropip.install(["pdfminer.six==20260107", "openpyxl"])
await micropip.install(["pdfplumber==0.11.11"], deps=False)
`);

    setUploadStatus("Loading statement parser…");
    py.FS.mkdir("/app");
    for (const name of MODULES) {
      const src = await (await fetch(`python/${name}`)).text();
      py.FS.writeFile(`/app/${name}`, src);
    }
    const glue = await (await fetch("glue.py")).text();
    py.FS.writeFile("/app/glue.py", glue);
    await py.runPythonAsync("import sys; sys.path.insert(0, '/app'); import glue");

    state.categories = JSON.parse(await py.runPythonAsync("glue.CATEGORIES_JSON"));
    state.ready = true;
    $("processBtn").disabled = false;
    $("processBtn").textContent = "Convert";
    setUploadStatus("Ready — choose a statement.", "ok");
  } catch (err) {
    setUploadStatus(`Engine failed to load: ${err.message || err}`, "error");
    console.error(err);
  }
}

/* ----------------------------------------------------------------- display */
function renderAccount() {
  const meta = state.meta || {};
  $("bankName").textContent = meta.bank || "—";
  $("statementPeriod").textContent =
    meta.periodFrom || meta.periodTo
      ? `${meta.periodFrom || "—"} → ${meta.periodTo || "—"}` : "—";
  $("accountName").value = state.account.name || "";
  $("accountNumber").value = state.account.number || meta.account || "";
}

function renderTable() {
  const body = $("txnTable").querySelector("tbody");
  if (!state.txns.length) {
    body.innerHTML = '<tr><td colspan="7" class="empty">No transactions yet</td></tr>';
    return;
  }
  body.innerHTML = state.txns.map((t, i) => {
    const opts = state.categories.map((c) =>
      `<option value="${esc(c)}"${c === t.category ? " selected" : ""}>${esc(c)}</option>`
    ).join("");
    const cell = (field, value, cls = "") =>
      `<input class="cell ${cls}" data-i="${i}" data-field="${field}" value="${esc(value ?? "")}">`;
    return `<tr>
      <td>${cell("date", t.date)}</td>
      <td>${cell("narration", t.narration)}</td>
      <td>${cell("ref_no", t.ref_no)}</td>
      <td>${cell("debit", t.debit ?? "", "num")}</td>
      <td>${cell("credit", t.credit ?? "", "num")}</td>
      <td>${cell("balance", t.balance ?? "", "num")}</td>
      <td><select class="cell" data-i="${i}" data-field="category">${opts}</select></td>
    </tr>`;
  }).join("");
}

function renderXml() {
  $("xmlView").value = state.xml;
}

function renderPdf(bytes, name) {
  if (state.previewUrl) URL.revokeObjectURL(state.previewUrl);
  const ext = (name.split(".").pop() || "").toLowerCase();
  const isImage = ["png", "jpg", "jpeg", "webp", "bmp", "tiff"].includes(ext);
  const mime = isImage ? `image/${ext === "jpg" ? "jpeg" : ext}` : "application/pdf";
  state.previewUrl = URL.createObjectURL(new Blob([bytes], { type: mime }));
  $("pdfBox").innerHTML = isImage
    ? `<img src="${state.previewUrl}" alt="Statement image">`
    : `<iframe src="${state.previewUrl}" title="PDF preview"></iframe>`;
}

/* --------------------------------------------------------------- pipeline */
async function processFile() {
  if (!state.ready) return;
  const file = state.file;
  if (!file) {
    setUploadStatus("Choose a PDF to convert.", "error");
    return;
  }
  const bytes = new Uint8Array(await file.arrayBuffer());
  const name = file.name;
  state.bytes = bytes;
  state.fileName = name;
  showFile(name, bytes.length);
  renderPdf(bytes, name);

  const wantsPassword = document.querySelector('input[name="locked"]:checked').value === "yes";
  if (looksEncrypted(bytes) && (!wantsPassword || !$("password").value.trim())) {
    revealPassword("🔐 This PDF is password protected. Enter the password above, then click Convert again.");
    return;
  }
  const pw = wantsPassword ? $("password").value : null;
  const py = state.py;
  try { py.FS.unlink("/tmp/input.pdf"); } catch (_) { /* new file */ }
  py.FS.writeFile("/tmp/input.pdf", bytes);
  py.globals.set("PW_JSON", JSON.stringify(pw));

  setUploadStatus("Extracting transactions…");
  const t0 = performance.now();
  try {
    const out = await py.runPythonAsync(
      'glue.process("/tmp/input.pdf", glue.json.loads(PW_JSON))');
    const data = JSON.parse(out);
    state.txns = data.transactions;
    state.meta = data.meta;
    state.xml = data.xml;
    state.tally = data.tally;
    state.account.number = data.meta.account || "";
    renderAccount();
    renderTable();
    renderXml();
    enable(true);
    setExportStatus("");
    const secs = ((performance.now() - t0) / 1000).toFixed(1);
    setResultStatus(
      `${data.transactions.length} txns · ${shortBanner(data.banner)} · ` +
      `${data.meta.bank || "Unknown"} · ${secs}s`, "ok");
    showPage("result");
  } catch (err) {
    enable(false);
    const msg = String(err.message || err);
    if (msg.includes("PASSWORD_REQUIRED") || msg.toLowerCase().includes("password")) {
      revealPassword("🔐 Wrong or missing password. Enter the correct password above and click Convert again.");
    } else {
      setUploadStatus(`Conversion failed: ${msg.split("\n")[0].slice(0, 300)}`, "error");
    }
    console.error(err);
  }
}

async function applyEdits() {
  if (!state.ready || !state.txns.length) return;
  document.querySelectorAll("#txnTable .cell").forEach((el) => {
    const i = Number(el.dataset.i);
    const field = el.dataset.field;
    let value = el.value.trim();
    if (["debit", "credit", "balance"].includes(field)) {
      value = value === "" ? null : Number(value.replace(/,/g, ""));
    }
    if (state.txns[i]) state.txns[i][field] = value;
  });

  state.account.name = $("accountName").value.trim();
  state.account.number = $("accountNumber").value.trim();
  const py = state.py;
  py.globals.set("TXNS_JSON", JSON.stringify(state.txns));
  py.globals.set("META_JSON", JSON.stringify(state.meta));
  py.globals.set("ACCOUNT_JSON", JSON.stringify(state.account));
  try {
    const out = await py.runPythonAsync(
      "glue.refresh(glue.json.loads(TXNS_JSON), glue.json.loads(META_JSON), glue.json.loads(ACCOUNT_JSON))");
    const data = JSON.parse(out);
    state.txns = data.transactions;
    state.xml = data.xml;
    state.tally = data.tally;
    renderTable();
    renderXml();
    setResultStatus(`✅ Applied · ${shortBanner(data.banner)}`, "ok");
  } catch (err) {
    setResultStatus(`Could not apply edits: ${err.message || err}`, "error");
  }
}

/* ---------------------------------------------------------------- exports */
function download(blob, filename) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

async function syncXmlOutputs() {
  if (!state.ready || !state.txns.length) return;
  const py = state.py;
  state.account.name = $("accountName").value.trim();
  state.account.number = $("accountNumber").value.trim();
  py.globals.set("TXNS_JSON", JSON.stringify(state.txns));
  py.globals.set("META_JSON", JSON.stringify(state.meta));
  py.globals.set("ACCOUNT_JSON", JSON.stringify(state.account));
  state.xml = await py.runPythonAsync(
    "glue.build_xml(glue.json.loads(TXNS_JSON), glue.json.loads(META_JSON), glue.json.loads(ACCOUNT_JSON))");
  state.tally = await py.runPythonAsync("glue.build_tally(glue.json.loads(TXNS_JSON))");
  renderXml();
}

async function exportXml() {
  await syncXmlOutputs();
  download(new Blob([state.xml], { type: "application/xml;charset=utf-8" }),
           "statement.xml");
  setExportStatus("✅ Statement XML downloaded.", "ok");
}

async function exportTally() {
  await syncXmlOutputs();
  download(new Blob([state.tally], { type: "application/xml;charset=utf-8" }),
           "tally_vouchers.xml");
  setExportStatus("✅ Tally XML downloaded.", "ok");
}

async function exportExcel() {
  const py = state.py;
  py.globals.set("TXNS_JSON", JSON.stringify(state.txns));
  try {
    await py.runPythonAsync("glue.export_excel(glue.json.loads(TXNS_JSON))");
    const bytes = py.FS.readFile("/tmp/out.xlsx");
    download(new Blob([bytes], {
      type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    }), "statement.xlsx");
    setExportStatus("✅ Excel downloaded.", "ok");
  } catch (err) {
    setExportStatus(`Excel export failed: ${err.message || err}`, "error");
  }
}

/* ------------------------------------------------------------------ events */
document.querySelectorAll('input[name="locked"]').forEach((el) => {
  el.addEventListener("change", () => {
    $("passwordField").hidden = el.value !== "yes" || !el.checked;
  });
});

$("infoBtn").addEventListener("click", () => {
  const panel = $("infoPanel");
  panel.hidden = !panel.hidden;
});

$("fileInput").addEventListener("change", (e) => {
  const file = e.target.files[0];
  if (!file) return;
  state.file = file;
  showFile(file.name, file.size);
  setUploadStatus("Ready to convert.", "ok");
});

const dropzone = $("dropzone");
["dragenter", "dragover"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.add("dragover"); }));
["dragleave", "drop"].forEach((ev) =>
  dropzone.addEventListener(ev, (e) => { e.preventDefault(); dropzone.classList.remove("dragover"); }));
dropzone.addEventListener("drop", (e) => {
  const file = e.dataTransfer.files[0];
  if (!file) return;
  state.file = file;
  showFile(file.name, file.size);
  setUploadStatus("Ready to convert.", "ok");
});

$("processBtn").addEventListener("click", processFile);
$("backBtn").addEventListener("click", () => showPage("upload"));
$("applyBtn").addEventListener("click", applyEdits);
$("xmlBtn").addEventListener("click", exportXml);
$("xlsxBtn").addEventListener("click", exportExcel);
$("tallyBtn").addEventListener("click", exportTally);

init();
