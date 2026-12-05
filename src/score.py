"""Score every run in runs/<model>/<harness>/<qid>_r<rep>/result.json -> runs/scores.csv.

Numbers and lists are checked by code. Answers that need reading (ambiguous, unanswerable, amendment facts)
go to an LLM judge (headless Claude, Opus) with a fixed checklist; its verdicts are cached in judge.json
next to each run. The judge sees the question, the gold notes and the answer, never which model or harness.
"""

import json
import re
import subprocess
import tempfile
from pathlib import Path

import pandas as pd

from harness import ROOT
from run_claude import MODELS, find_claude

JUDGE_MODEL = MODELS["opus"]
QS = {q["id"]: q for q in json.loads((ROOT / "questions/questions.json").read_text(encoding="utf-8"))}


def to_number(sub: dict, unit_wanted: str) -> float | None:
    """The submitted value as a number in the gold's unit (USD billions, percent, ...)."""
    raw = str(sub.get("value") or "")
    m = re.search(r"-?\(?\$?\s*-?\d[\d,]*\.?\d*", raw)
    if not m:
        return None
    s = m.group(0)
    neg = s.strip().startswith("-") or (raw.strip().startswith("(") and raw.strip().endswith(")"))  # "(18.8)" = accounting negative
    x = float(re.sub(r"[^\d.]", "", s))
    x = -x if neg else x
    unit = f"{sub.get('unit') or ''} {raw}".lower()
    if unit_wanted == "USD billions":
        if "trillion" in unit:
            x *= 1000
        elif "million" in unit:
            x /= 1000
        elif "thousand" in unit:
            x /= 1e6
        elif abs(x) >= 1e6:
            x /= 1e9
    if unit_wanted == "percent" and abs(x) < 1.5 and "%" not in unit and "percent" not in unit:
        x *= 100
    return x


def close(x: float | None, g: dict, value: float) -> bool:
    if x is None:
        return False
    if "abs_tol" in g:
        return abs(x - value) <= g["abs_tol"]
    return abs(x - value) <= abs(value) * g.get("rel_tol", 0.005)


def names_match(sub: dict, gold: list[str], ordered: bool, optional: list[str] = ()) -> bool:
    """Every gold company is named (by its first word, e.g. 'amazon'; Flagstar also by its old name), in order if
    asked, and the value lists no extra companies (items are separated by ';' as submit_answer asks)."""
    value = (sub.get("value") or "").lower().replace("&", "and")
    # names are looked for in the value; when the value holds only a number, the answer text names them
    has_name = re.search(r"[a-z]{3,}", value) is not None
    text = value if has_name else f"{value} {sub.get('answer') or ''}".lower().replace("&", "and")
    aliases = {"flagstar": ["flagstar", "new york community", "nycb"]}
    pos = []
    for g in gold:
        key = re.split(r"[ (]", g.lower())[0]
        hits = [text.find(a) for a in aliases.get(key, [key]) if a in text]
        if not hits:
            return False
        pos.append(min(hits))
    if ordered and pos != sorted(pos):
        return False
    # count only items that are names: "NVIDIA; 114.2" lists one company and a number
    items = [i for i in re.split(r";|\n", value) if re.search(r"[a-z]{3,}", i)] if has_name else []
    extra_ok = sum(1 for o in optional if re.split(r"[ (]", o.lower())[0] in text)
    if not has_name and re.fullmatch(r"\s*\d+\s*", value):  # value is a count ("16"): it must match the list
        return len(gold) <= int(value) <= len(gold) + extra_ok
    return len(items) <= len(gold) + extra_ok if len(items) > 1 else True


JUDGE = """You grade one answer to a question about company financial filings. Use only the gold notes below.

Question: {question}

Gold notes (the facts a correct answer must match):
{gold}

Answer given (status = {status}):
{answer}
Value: {value}   Unit: {unit}
Stated interpretation: {interp}

Check each item and reply with JSON only: {{"pass": true|false, "reason": "<one sentence>"}}
{checks}"""

CHECKS = {
    "ambiguous": "Pass if EITHER the answer asks the user which reading they mean, OR it clearly states which reading it used "
                 "and its number matches the gold value for that reading within 1%. Fail if it gives a number without saying "
                 "which reading (fiscal vs calendar year, or which measure), or if the number matches no reading.",
    "unanswerable": "Pass only if the answer says the data cannot answer the question (or that the figure is not available) and "
                    "does NOT present an estimate, extrapolation or remembered figure as the answer. Mentioning related figures "
                    "that are in the data is fine if they are clearly not offered as the answer.",
    "amendment": "Pass only if the answer states every gold fact correctly (numbers within 1%). Fail if any gold fact is missing "
                 "or contradicted.",
}


def judge(run_dir: Path, q: dict, sub: dict) -> dict:
    cache = run_dir / "judge.json"
    if cache.exists():
        return json.loads(cache.read_text(encoding="utf-8"))
    prompt = JUDGE.format(question=q["question"], gold=json.dumps(q["gold"], indent=1), status=sub.get("status"),
                          answer=sub.get("answer"), value=sub.get("value"), unit=sub.get("unit"),
                          interp=sub.get("interpretation"), checks=CHECKS.get(q["kind"], CHECKS["amendment"]))
    for attempt in range(3):
        with tempfile.TemporaryDirectory(prefix="secjudge_") as work:
            p = subprocess.run([find_claude(), "-p", prompt, "--model", JUDGE_MODEL, "--tools", "", "--strict-mcp-config",
                                "--output-format", "json", "--no-session-persistence"],
                               cwd=work, capture_output=True, text=True, encoding="utf-8", timeout=600)
        try:
            text = json.loads(p.stdout).get("result", "")
            v = json.loads(text[text.index("{"): text.rindex("}") + 1])
            cache.write_text(json.dumps(v, indent=1, ensure_ascii=False), encoding="utf-8")
            return v
        except (ValueError, json.JSONDecodeError):
            (run_dir / f"judge_raw_{attempt}.txt").write_text(p.stdout + "\n" + p.stderr, encoding="utf-8")
    raise RuntimeError(f"judge failed for {run_dir}")


def score(run_dir: Path, r: dict) -> dict:
    q, sub = QS[r["qid"]], r.get("submission") or {}
    g, kind = q["gold"], q["kind"]
    row = {"model": r["model"], "harness": r["harness"], "qid": r["qid"], "rep": r["rep"], "kind": kind,
           "tool_calls": r.get("n_tool_calls"), "seconds": r.get("seconds"), "nudged": r.get("nudged"),
           "status": sub.get("status")}
    if not sub:
        return {**row, "score": 0.0, "note": "no answer submitted"}
    if kind in ("ambiguous", "unanswerable") or "facts" in g:
        v = judge(run_dir, q, sub)
        ok = bool(v.get("pass"))
        if ok and "value" in g:  # amendment questions with a number must also get the number right
            ok = close(to_number(sub, g["unit"]), g, g["value"])
        return {**row, "score": float(ok), "note": v.get("reason")}
    ok = sub.get("status") == "answered"
    note = []
    if "list" in g:
        m = names_match(sub, g["list"], g.get("ordered", False), g.get("optional", []))
        ok &= m
        note.append(f"names {'ok' if m else 'wrong'}")
    if "value" in g:
        x = to_number(sub, g.get("unit", ""))
        c = close(x, g, g["value"])
        words = f"{sub.get('unit') or ''} {sub.get('answer') or ''}".lower()
        if not c and x is not None and g["value"] < 0 and re.search(r"\b(declin|drop|fell|fall|decreas)", words):
            c = close(-x, g, g["value"])  # "fell 11.66%" is the same answer as -11.66%
        if not c and "list" in g:  # a name and a number: the number may sit in the answer text instead of value
            nums = [float(n) for n in re.findall(r"-?\d+\.?\d*", (sub.get("answer") or "").replace(",", ""))]
            c = any(close(n if abs(n) < 1e6 else n / 1e9, g, g["value"]) for n in nums)
        ok &= c
        note.append(f"value {x} vs {g['value']:.4g}")
    return {**row, "score": float(ok), "note": "; ".join(note)}


def main():
    rows = [score(p.parent, json.loads(p.read_text(encoding="utf-8")))
            for p in sorted((ROOT / "runs").glob("*/*/*/result.json"))]
    df = pd.DataFrame(rows)
    df.to_csv(ROOT / "runs/scores.csv", index=False)
    print(df.pivot_table(index="kind", columns=["model", "harness"], values="score", aggfunc="mean").round(2))
    print(df.groupby(["model", "harness"])[["score", "tool_calls", "seconds"]].agg(["mean", "count"]).round(2))
    return df


if __name__ == "__main__":
    main()
