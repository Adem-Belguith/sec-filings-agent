"""Apply ontology/certification.json to Auto Ontology (the human review step), or undo it.

  certify:          term descriptions, column descriptions (marked certified) and reviewed SQL attributes
                    (each validated by Auto Ontology before it is created)
  --restore-draft:  put back the draft text from ontology/terms_draft.json and delete the SQL attributes,
                    so the draft condition can be tested again
  --export:         write the live SQL attributes to ontology/sql_attributes_export.json (for Colab)

Usage: python src/certify.py [--restore-draft | --export]
"""

import json
import re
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


def data(x):
    return x.get("data", x) if isinstance(x, dict) else x


def export():
    """Write the live certified SQL attributes to ontology/sql_attributes_export.json, for places where Auto
    Ontology cannot run (Colab): the business tools read this file instead (AO_SNAPSHOT)."""
    draft = json.loads((ROOT / "ontology/terms_draft.json").read_text(encoding="utf-8"))
    out = {}
    for name, t in draft.items():
        for a in data(api("GET", f"/api/terms/{t['term']['id']}/sql-attributes")) or []:
            out[a["name"]] = {"term": name, "description": a.get("description"), "expression": a.get("expression") or a.get("sql")}
    (ROOT / "ontology/sql_attributes_export.json").write_text(json.dumps(out, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"exported {len(out)} SQL attributes: {', '.join(out)}")


def main():
    if "--export" in sys.argv:
        return export()
    restore = "--restore-draft" in sys.argv
    draft = json.loads((ROOT / "ontology/terms_draft.json").read_text(encoding="utf-8"))
    cert = json.loads((ROOT / "ontology/certification.json").read_text(encoding="utf-8"))
    term_id = {name: t["term"]["id"] for name, t in draft.items()}
    cols = {f"{c['primary_column']['table_name']}.{c['source_column']}": (t["term"]["id"], c)
            for t in draft.values() for c in t["columns"]}
    missing = [k for k in cert["columns"] if k not in cols] + [k for k in cert["terms"] if k not in term_id]
    if missing:
        raise SystemExit(f"not in the ontology: {missing}")

    # SQL attributes: always start from none, so re-running never duplicates them
    for tid in term_id.values():
        for a in data(api("GET", f"/api/terms/{tid}/sql-attributes")) or []:
            api("DELETE", f"/api/sql-attributes/{a['id']}")

    for name in cert["terms"]:
        desc = (draft[name]["term"].get("description") or "") if restore else cert["terms"][name]
        api("PATCH", f"/api/terms/{term_id[name]}", json={"description": desc, "description_certified": not restore})
    for key in cert["columns"]:
        tid, c = cols[key]
        desc = c.get("description") if restore else cert["columns"][key]
        api("PATCH", f"/api/terms/{tid}/column-attributes/{c['id']}", json={"description": desc, "certified": not restore})
    n_sql = 0
    if not restore:
        done = {}  # a definition may build on earlier ones: {Total revenue} is replaced by that attribute's SQL
        for a in cert["sql_attributes"]:
            sql = re.sub(r"\{([^{}]+)\}", lambda m: done[m.group(1)], a["sql"])
            v = data(api("POST", "/api/sql-attributes/validate", json={"expression": sql, "term_id": term_id[a["term"]]}))
            if not v.get("valid"):
                raise SystemExit(f"Auto Ontology rejected '{a['name']}': {json.dumps(v)[:300]}")
            api("POST", "/api/sql-attributes", json={"name": a["name"], "description": a["description"],
                                                     "expression": sql, "term_id": term_id[a["term"]]})
            done[a["name"]] = sql
            n_sql += 1
    print(f"{'draft restored' if restore else 'certified'}: {len(cert['terms'])} terms, {len(cert['columns'])} columns, "
          f"{n_sql} SQL attributes")


if __name__ == "__main__":
    main()
