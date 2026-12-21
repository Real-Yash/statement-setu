"""Copy the core Python modules and sample PDF into the static web folder.

Run this after changing any parser/exporter so the browser build stays in sync
with the desktop/Gradio app::

    python web/sync.py
"""

import os
import shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

MODULES = [
    "constants.py", "validate.py", "categorize.py", "extraction.py",
    "statement_xml.py", "excel_export.py", "tally_export.py",
]
SAMPLES = ["sample_digital.pdf"]


def main():
    py_dir = os.path.join(HERE, "python")
    sample_dir = os.path.join(HERE, "samples")
    os.makedirs(py_dir, exist_ok=True)
    os.makedirs(sample_dir, exist_ok=True)
    for name in MODULES:
        shutil.copy2(os.path.join(ROOT, name), os.path.join(py_dir, name))
    for name in SAMPLES:
        shutil.copy2(os.path.join(ROOT, "samples", name),
                     os.path.join(sample_dir, name))
    print(f"Synced {len(MODULES)} modules and {len(SAMPLES)} sample(s) into {HERE}")


if __name__ == "__main__":
    main()
