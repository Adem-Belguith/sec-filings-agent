"""Run Claude (headless Claude Code, `claude -p`, on the user's subscription) on the questions.

The agent runs in an empty temporary folder with no built-in tools: it can only use the sec MCP server,
so it cannot read the project files or the gold answers.
Runs go to runs/<model>/<harness>/<qid>_r<rep>/ (events.jsonl, result.json).

Usage: python src/run_claude.py --harness H0 [--model haiku] [--questions L01,L02] [--reps 1]
"""

import argparse
import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from harness import HARNESSES, NUDGE, ROOT, check_ontology, load_questions, mcp_server_spec, system_prompt

MODELS = {"haiku": "claude-haiku-5-5", "opus": "claude-opus-5-5"}
TIMEOUT_S = 15 * 60


def find_claude() -> str:
    found = shutil.which("claude")
    if found:
        return found
    exes = sorted(Path.home().glob(".vscode/extensions/anthropic.claude-code-*/resources/native-binary/claude.exe"))
    if not exes:
        raise SystemExit("Claude Code executable not found")
    return str(exes[-1])


def _call(cmd: list[str], work: Path) -> tuple[str, str, int]:
    try:
        p = subprocess.run(cmd, cwd=work, capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S)
        return p.stdout, p.stderr, p.returncode
    except subprocess.TimeoutExpired as e:
        out = e.stdout.decode("utf-8", "replace") if isinstance(e.stdout, bytes) else (e.stdout or "")
        return out, "timeout", -1


def _forget_session(work: Path):
    """Sessions are kept so a reminder can resume them; delete them afterwards (they hold no project data)."""
    key = "".join(c if c.isalnum() else "-" for c in str(work.resolve()))
    for d in (Path.home() / ".claude/projects").glob("*"):
        if d.name.lower() == key.lower() or d.name.lower().endswith(work.name.lower()):
            shutil.rmtree(d, ignore_errors=True)


def _events(stdout: str) -> list[dict]:
    out = []
    for line in stdout.splitlines():
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return out


def run_one(claude: str, model: str, harness: str, q: dict, rep: int) -> dict:
    out = ROOT / "runs" / model / harness / f"{q['id']}_r{rep}"
    if (out / "result.json").exists():
        return json.loads((out / "result.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    submit = out / "submission.json"
    submit.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory(prefix="secrun_") as tmp:
        work = Path(tmp)
        (work / "system.md").write_text(system_prompt(harness), encoding="utf-8")
        (work / "mcp.json").write_text(json.dumps({"mcpServers": {"sec": mcp_server_spec(harness, submit)}}), encoding="utf-8")
        base = [claude, "-p", "--system-prompt-file", "system.md", "--tools", "", "--strict-mcp-config",
                "--mcp-config", "mcp.json", "--allowedTools", "mcp__sec", "--model", MODELS[model],
                "--effort", "high", "--output-format", "stream-json", "--verbose"]
        t0 = time.time()
        stdout, stderr, code = _call(base + [q["question"]], work)
        events = _events(stdout)
        nudged = False
        if not submit.exists():
            sid = next((e.get("session_id") for e in events if e.get("session_id")), None)
            if sid:
                nudged = True
                s2, e2, code = _call(base + ["--resume", sid, NUDGE], work)
                events += _events(s2)
                stderr += e2
        seconds = round(time.time() - t0, 1)
        _forget_session(work)
    (out / "events.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in events), encoding="utf-8")
    tool_calls = [c for e in events if e.get("type") == "assistant"
                  for c in e.get("message", {}).get("content", []) if c.get("type") == "tool_use"]
    final = next((e for e in reversed(events) if e.get("type") == "result"), {})
    result = {"model": MODELS[model], "harness": harness, "qid": q["id"], "rep": rep, "exit_code": code,
              "seconds": seconds, "n_tool_calls": len(tool_calls),
              "tools_used": sorted({c["name"].removeprefix("mcp__sec__") for c in tool_calls}),
              "nudged": nudged, "cost_usd": final.get("total_cost_usd"), "stderr": stderr[-500:],
              "submission": json.loads(submit.read_text(encoding="utf-8")) if submit.exists() else None}
    if result["submission"] is not None:
        (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", required=True, choices=list(HARNESSES))
    ap.add_argument("--model", default="haiku", choices=list(MODELS))
    ap.add_argument("--questions")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--first-rep", type=int, default=1, help="start at this round (to finish an interrupted run)")
    a = ap.parse_args()
    check_ontology(a.harness)
    claude = find_claude()
    for rep in range(a.first_rep, a.reps + 1):
        for q in load_questions(a.questions):
            r = run_one(claude, a.model, a.harness, q, rep)
            s = r.get("submission") or {}
            print(f"{a.model} {a.harness} {q['id']} r{rep}: {r['seconds']}s, {r['n_tool_calls']} tools, "
                  f"status={s.get('status')} value={str(s.get('value'))[:60]!r}", flush=True)


if __name__ == "__main__":
    main()
