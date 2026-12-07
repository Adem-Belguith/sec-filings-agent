"""Build the Colab upload and notebook for one batch of runs.

  python colab/build.py NAME CHUNK [CHUNK ...]      a CHUNK is  name:harness:ids:first_round:last_round
  e.g. python colab/build.py t2dev d1:T2:L01,L04,L10:1:1

Writes colab/NAME_upload.zip (SEC data dump, exported ontology definitions, the repo's code, run_colab.py and
chunks.json) and colab/NAME.ipynb (setup, then one cell per chunk that zips its results for download).
"""

import io
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "colab"


def code_zip() -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for folder in ["src", "harnesses", "questions", "ollama"]:
            for f in sorted((ROOT / folder).rglob("*")):
                if f.is_file() and "__pycache__" not in f.parts:
                    z.write(f, f.relative_to(ROOT).as_posix())
    return buf.getvalue()


def main():
    name, specs = sys.argv[1], sys.argv[2:]
    chunks = {}
    for s in specs:
        cname, harness, ids, first, last = s.split(":")
        chunks[cname] = [[harness, ids.split(","), int(first), int(last)]]
    up = HERE / f"{name}_upload.zip"
    with zipfile.ZipFile(up, "w") as z:
        z.write(ROOT / "kaggle/data/sec.sql.gz", "sec.sql.gz")
        z.write(ROOT / "ontology/sql_attributes_export.json", "ontology_sql_attributes.json")
        z.writestr("code.zip", code_zip())
        z.write(HERE / "run_colab.py", "run_colab.py")
        z.writestr("chunks.json", json.dumps(chunks, indent=1))

    def md(s): return {"cell_type": "markdown", "metadata": {}, "source": s}
    def code(s): return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [], "source": s}
    cells = [
        md(f"# SEC agent on Colab: {name}\n\n1. Runtime -> Change runtime type -> T4 GPU.\n2. Runtime -> Run all.\n"
           f"3. Upload **{up.name}** in the Files panel (left); cell 2 waits for it.\n"
           "4. After each chunk, download its **part_*.zip** from the Files panel. Keep this tab open."),
        code("!nvidia-smi -L   # must show a Tesla T4"),
        code(f"import os, time, zipfile\nf = '/content/{up.name}'\nprint('waiting for', f, flush=True)\n"
             "while True:\n    if os.path.exists(f):\n        a = os.path.getsize(f); time.sleep(5)\n"
             "        if os.path.getsize(f) == a and zipfile.is_zipfile(f):\n            break\n    time.sleep(5)\n"
             "zipfile.ZipFile(f).extractall('/content/in')\nprint(sorted(os.listdir('/content/in')))"),
        code("import sys\nsys.path.insert(0, '/content/in')\nimport run_colab as rc\nrc.setup()"),
    ] + [code(f"rc.run_chunk('{c}')") for c in chunks]
    nb = {"cells": cells, "metadata": {"accelerator": "GPU", "colab": {"gpuType": "T4", "provenance": []},
          "kernelspec": {"name": "python3", "display_name": "Python 3"}}, "nbformat": 4, "nbformat_minor": 0}
    (HERE / f"{name}.ipynb").write_text(json.dumps(nb, indent=1), encoding="utf-8")
    print(f"{up.name} ({up.stat().st_size // 1024} KB) and {name}.ipynb: " +
          ", ".join(f"{c} = {v[0][0]} x {len(v[0][1])} questions, rounds {v[0][2]}-{v[0][3]}" for c, v in chunks.items()))


if __name__ == "__main__":
    main()
