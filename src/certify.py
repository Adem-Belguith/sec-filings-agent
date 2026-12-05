"""Apply ontology/certification.json to Auto Ontology: the human review step.

Column descriptions are replaced and marked certified. --restore-draft puts the original
draft text back (from ontology/terms_draft.json), so the draft condition can be tested again.
Usage: python src/certify.py [--restore-draft]
"""

import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l)
BASE, H = ENV["AUTO_ONTOLOGY_API_URL"], {"x-api-key": ENV["AUTO_ONTOLOGY_API_TOKEN"], "Origin": ENV["AUTO_ONTOLOGY_API_URL"]}


def api(method, path, **kw):
    r = requests.request(method, BASE + path, headers=H, timeout=120, **kw)
    if not r.ok:
        raise RuntimeError(f"{method} {path}: HTTP {r.status_code} {r.text[:300]}")
    return r.json() if r.text else {}


def main():
    draft = json.loads((ROOT / "ontology/terms_draft.json").read_text(encoding="utf-8"))
    cols = {f"{c['primary_column']['table_name']}.{c['source_column']}": (t["term"]["id"], c)
            for t in draft.values() for c in t["columns"]}
    if "--restore-draft" in sys.argv:
        wanted = {k: (cols[k][1].get("description"), False) for k in json.loads(
            (ROOT / "ontology/certification.json").read_text(encoding="utf-8"))["columns"]}
    else:
        cert = json.loads((ROOT / "ontology/certification.json").read_text(encoding="utf-8"))
        missing = [k for k in cert["columns"] if k not in cols]
        if missing:
            raise SystemExit(f"columns not in the ontology: {missing}")
        wanted = {k: (v, True) for k, v in cert["columns"].items()}
    for key, (desc, certified) in wanted.items():
        term_id, c = cols[key]
        api("PATCH", f"/api/terms/{term_id}/column-attributes/{c['id']}", json={"description": desc, "certified": certified})
        print(f"  {key}: {'certified' if certified else 'draft restored'}")


if __name__ == "__main__":
    main()
