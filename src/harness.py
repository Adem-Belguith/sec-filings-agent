"""Harness definitions shared by the Claude and Kimi runners.

Each harness = which tool layers the server switches on + which prompt files make the system prompt
+ which state the ontology must be in (None = the ontology is not used).
"""

import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l)

HARNESSES = {
    "H0":     {"layers": ["base"],                                  "prompts": ["base"],                         "ontology": None},
    "O_draft": {"layers": ["base", "ontology"],                     "prompts": ["base", "ontology"],             "ontology": "draft"},
    "O_cert": {"layers": ["base", "ontology"],                      "prompts": ["base", "ontology"],             "ontology": "certified"},
    "K":      {"layers": ["base", "checks"],                        "prompts": ["base", "checks"],               "ontology": None},
    "G":      {"layers": ["base", "checks", "guard"],               "prompts": ["base", "checks"],               "ontology": None},
    "G_cert": {"layers": ["base", "checks", "guard", "ontology"],   "prompts": ["base", "checks", "ontology"],   "ontology": "certified"},
    # business tools compiled from the certified ontology's SQL attributes (read at server start)
    "T":      {"layers": ["base", "facts"],                         "prompts": ["base", "facts"],                "ontology": "certified"},
    # tools v2: more certified definitions (breakdowns, margin, fourth quarter) and the tools built on them
    "T2":     {"layers": ["base", "facts", "facts2"],               "prompts": ["base", "facts2"],               "ontology": "certified"},
}

NUDGE = "You have not called submit_answer yet. Call it now with your final answer."


def system_prompt(harness: str) -> str:
    return "".join((ROOT / "harnesses" / f"{p}.md").read_text(encoding="utf-8") for p in HARNESSES[harness]["prompts"])


def ontology_state() -> str:
    """'certified' if the certified column descriptions are live in Auto Ontology, else 'draft'."""
    h = {"x-api-key": ENV["AUTO_ONTOLOGY_API_TOKEN"]}
    base = ENV["AUTO_ONTOLOGY_API_URL"]
    d = lambda x: x.get("data", x) if isinstance(x, dict) else x
    for n in d(requests.get(f"{base}/api/exploration/semantic-graph", headers=h, timeout=60).json())["nodes"]:
        for c in d(requests.get(f"{base}/api/terms/{n['id']}/column-attributes", headers=h, timeout=60).json()):
            if c["source_column"] == "qtrs" and c["primary_column"]["table_name"] == "num":
                return "certified" if c.get("certified") else "draft"
    raise RuntimeError("num.qtrs not found in the ontology")


def check_ontology(harness: str):
    """Refuse to run if the live ontology is not in the state this harness needs, so conditions never mix."""
    want = HARNESSES[harness]["ontology"]
    if want == "certified" and ENV.get("AO_SNAPSHOT") and "ontology" not in HARNESSES[harness]["layers"]:
        return  # business tools read the exported certified definitions; the live ontology is not needed
    if want and ontology_state() != want:
        raise SystemExit(f"{harness} needs the {want} ontology, but Auto Ontology has the other one. "
                         f"Run: python src/certify.py{' --restore-draft' if want == 'draft' else ''}")


def mcp_server_spec(harness: str, submit_path: Path) -> dict:
    venv = ROOT / ".venv/Scripts/python.exe"  # the laptop's venv; elsewhere (Kaggle) the running Python
    return {"command": str(venv) if venv.exists() else sys.executable, "args": [str(ROOT / "src/sec_server.py")],
            "env": {"LAYERS": ",".join(HARNESSES[harness]["layers"]), "SUBMIT_PATH": str(submit_path)}}


def load_questions(ids: str | None = None) -> list[dict]:
    qs = json.loads((ROOT / "questions/questions.json").read_text(encoding="utf-8"))
    return [q for q in qs if not ids or q["id"] in ids.split(",")]
