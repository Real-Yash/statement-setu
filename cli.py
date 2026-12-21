"""CLI client for the StatementSetu API.

Examples:
    python cli.py --sample
    python cli.py --file statement.pdf --password secret --out ./result
    python cli.py --file statement.pdf --json --out ./result
"""

import argparse
import base64
import io
import json
import os
import sys
import zipfile

import httpx

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLE = os.path.join(HERE, "samples", "sample_digital.pdf")


def parse_args():
    p = argparse.ArgumentParser(description="Test StatementSetu from the CLI.")
    p.add_argument("--url", default="http://127.0.0.1:8010",
                   help="API base URL (default: http://127.0.0.1:8010)")
    p.add_argument("--file", help="Bank statement PDF/JPG/PNG to upload")
    p.add_argument("--sample", action="store_true",
                   help="Use the bundled digital-PDF sample")
    p.add_argument("--password", default="", help="PDF password, if any")
    p.add_argument("--out", default="converted", help="Output directory")
    p.add_argument("--json", action="store_true",
                   help="Use /convert/json instead of the ZIP endpoint")
    p.add_argument("--use-model", action="store_true",
                   help="Allow the text model for categorization (if loaded)")
    return p.parse_args()


def report(result):
    summary = result.get("summary", {})
    print(f"Source : {result.get('source')}")
    print(f"Rows   : {summary.get('count')}")
    print(f"Debits : {summary.get('total_debit')}")
    print(f"Credits: {summary.get('total_credit')}")
    print(f"Check  : {result.get('banner')}")
    meta = result.get("meta", {})
    print(f"Bank   : {meta.get('bank', 'Unknown')}")


def main():
    args = parse_args()
    path = SAMPLE if args.sample else args.file
    if not path or not os.path.exists(path):
        sys.exit("Provide --file <path> or use --sample.")

    with httpx.Client(timeout=120.0) as client:
        try:
            health = client.get(f"{args.url}/health")
            health.raise_for_status()
            print("Health :", health.json().get("status"))
        except Exception as exc:
            sys.exit(f"Cannot reach API at {args.url}: {exc}")

        with open(path, "rb") as f:
            files = {"file": (os.path.basename(path), f, "application/pdf")}
            data = {"password": args.password, "use_model": str(args.use_model).lower()}
            endpoint = "/convert/json" if args.json else "/convert"
            print(f"POST   : {args.url}{endpoint}")
            try:
                resp = client.post(f"{args.url}{endpoint}", files=files, data=data)
            except Exception as exc:
                sys.exit(f"Request failed: {exc}")
        if resp.status_code != 200:
            sys.exit(f"HTTP {resp.status_code}: {resp.text[:500]}")

        os.makedirs(args.out, exist_ok=True)
        if args.json:
            result = resp.json()
            with open(os.path.join(args.out, "statement.xml"), "w", encoding="utf-8") as f:
                f.write(result["statement_xml"])
            with open(os.path.join(args.out, "tally.xml"), "w", encoding="utf-8") as f:
                f.write(result["tally_xml"])
            with open(os.path.join(args.out, "statement.xlsx"), "wb") as f:
                f.write(base64.b64decode(result["xlsx_base64"]))
            with open(os.path.join(args.out, "transactions.json"), "w", encoding="utf-8") as f:
                json.dump(result["transactions"], f, indent=2, ensure_ascii=False)
            report(result)
        else:
            archive = zipfile.ZipFile(io.BytesIO(resp.content))
            archive.extractall(args.out)
            with open(os.path.join(args.out, "summary.json"), encoding="utf-8") as f:
                result = json.load(f)
            report(result)
        print(f"Saved  : {os.path.abspath(args.out)}")
        print("Files  : " + ", ".join(sorted(os.listdir(args.out))))


if __name__ == "__main__":
    main()
