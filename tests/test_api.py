"""API + CLI smoke tests (no live server needed for these)."""

import base64
import io
import json
import os
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
SAMPLE = os.path.join(ROOT, "samples", "sample_digital.pdf")

from fastapi.testclient import TestClient  # noqa: E402

from api import app  # noqa: E402

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_convert_zip():
    with open(SAMPLE, "rb") as f:
        r = client.post("/convert", files={"file": ("sample.pdf", f, "application/pdf")})
    assert r.status_code == 200
    z = zipfile.ZipFile(io.BytesIO(r.content))
    assert set(z.namelist()) == {
        "statement.xml", "tally.xml", "statement.xlsx",
        "transactions.json", "summary.json",
    }
    from lxml import etree
    root = etree.fromstring(z.read("statement.xml"))
    assert len(root.findall(".//Transaction")) == 40
    summary = json.loads(z.read("summary.json"))
    assert summary["summary"]["count"] == 40
    assert summary["meta"]["bank"] == "State Bank of India"
    assert z.read("statement.xlsx")[:2] == b"PK"


def test_convert_json():
    with open(SAMPLE, "rb") as f:
        r = client.post("/convert/json", files={"file": ("sample.pdf", f, "application/pdf")})
    assert r.status_code == 200
    data = r.json()
    assert len(data["transactions"]) == 40
    assert data["statement_xml"].startswith("<?xml")
    assert base64.b64decode(data["xlsx_base64"])[:2] == b"PK"


def test_bad_extension():
    r = client.post("/convert", files={"file": ("notes.txt", b"hello", "text/plain")})
    assert r.status_code == 400
