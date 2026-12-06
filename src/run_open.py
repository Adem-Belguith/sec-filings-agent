"""Run an open model on the questions: Qwen 3.5 4B on this laptop through Ollama (default), or Kimi K3.1 Pro on
NVIDIA's free endpoint (tried first; too slow and too often busy to benchmark, see docs).

It gets the same system prompt and the same MCP tool server as Claude. The loop is written here:
ask the model, run the tools it calls through the MCP server, send back the results, repeat until
it calls submit_answer (one reminder if it stops without submitting).
Runs go to runs/<model>/<harness>/<qid>_r<rep>/, so the scorer treats them like Claude's.

Usage: python src/run_open.py --harness H0 [--model qwen] [--questions L01] [--reps 1]
"""

import argparse
import asyncio
import json
import os
import time

import requests
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from harness import ENV, HARNESSES, NUDGE, ROOT, check_ontology, load_questions, mcp_server_spec, system_prompt

# name -> (model id, endpoint, needs the NVIDIA key). qwen3.5-4b-32k is qwen3.5:4b with a 32K context (16K overflowed: Ollama silently drops the start, question included)
# (Ollama's default on small GPUs is 4K, too short for tool results); built by ollama/Modelfile.
MODELS = {"qwen": ("qwen3.5-4b-32k", os.environ.get("OLLAMA_URL", "http://localhost:11434/v1/chat/completions"), False),
          "kimi": ("moonshotai/kimi-k3.1-pro", "https://integrate.api.nvidia.com/v1/chat/completions", True)}
MAX_STEPS = 40
TIMEOUT_S = 15 * 60


def chat(model: str, messages: list, tools: list) -> dict:
    """One model call; waits and retries when the endpoint is busy or rate-limited."""
    model_id, url, keyed = MODELS[model]
    headers = {"Authorization": "Bearer " + ENV["NVIDIA_API_KEY"]} if keyed else {}
    for attempt in range(6):
        r = requests.post(url, headers=headers, timeout=900,
                          json={"model": model_id, "messages": messages, "tools": tools, "max_tokens": 8192})
        if r.status_code in (429, 500, 502, 503, 504):
            time.sleep(10 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()


async def run_async(model: str, harness: str, q: dict, out) -> dict:
    submit = out / "submission.json"
    submit.unlink(missing_ok=True)
    spec = mcp_server_spec(harness, submit)
    params = StdioServerParameters(command=spec["command"], args=spec["args"], env={**os.environ, **spec["env"]})
    log, n_tools, used, nudged = [], 0, set(), False
    t0 = time.time()
    async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
        await session.initialize()
        tools = [{"type": "function", "function": {"name": t.name, "description": t.description or "",
                                                     "parameters": t.input_schema}} for t in (await session.list_tools()).tools]
        messages = [{"role": "system", "content": system_prompt(harness)}, {"role": "user", "content": q["question"]}]
        for _ in range(MAX_STEPS):
            if time.time() - t0 > TIMEOUT_S:
                break
            resp = await asyncio.to_thread(chat, model, messages, tools)
            msg = resp["choices"][0]["message"]
            log.append({"type": "assistant", "message": msg, "usage": resp.get("usage")})
            calls = msg.get("tool_calls") or []
            messages.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": calls} if calls
                            else {"role": "assistant", "content": msg.get("content") or ""})
            for c in calls:
                name = c["function"]["name"]
                try:
                    args = json.loads(c["function"].get("arguments") or "{}")
                    res = await session.call_tool(name, args)
                    text = "\n".join(getattr(x, "text", "") for x in res.content)
                except Exception as e:  # bad JSON or a tool error goes back to the model, as Claude Code does
                    text = f"Tool error: {e}"
                n_tools += 1
                used.add(name)
                log.append({"type": "tool_result", "name": name, "content": text[:4000]})
                messages.append({"role": "tool", "tool_call_id": c["id"], "content": text})
            if submit.exists():
                break
            if not calls:
                if nudged:
                    break
                nudged = True
                messages.append({"role": "user", "content": NUDGE})
    return {"log": log, "n_tool_calls": n_tools, "tools_used": sorted(used), "nudged": nudged,
            "seconds": round(time.time() - t0, 1), "submission": json.loads(submit.read_text(encoding="utf-8")) if submit.exists() else None}


def run_one(model: str, harness: str, q: dict, rep: int) -> dict:
    out = ROOT / "runs" / model / harness / f"{q['id']}_r{rep}"
    if (out / "result.json").exists():
        return json.loads((out / "result.json").read_text(encoding="utf-8"))
    out.mkdir(parents=True, exist_ok=True)
    try:
        r = asyncio.run(run_async(model, harness, q, out))
        err = ""
    except Exception as e:
        r, err = {"log": [], "n_tool_calls": 0, "tools_used": [], "nudged": False, "seconds": None, "submission": None}, repr(e)[:500]
    (out / "events.jsonl").write_text("\n".join(json.dumps(e, ensure_ascii=False) for e in r.pop("log")), encoding="utf-8")
    result = {"model": MODELS[model][0], "harness": harness, "qid": q["id"], "rep": rep, "error": err, **r}
    if not err:  # a run without an answer is a result too (scored 0); only crashed runs are left to rerun
        (out / "result.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--harness", required=True, choices=list(HARNESSES))
    ap.add_argument("--model", default="qwen", choices=list(MODELS))
    ap.add_argument("--questions")
    ap.add_argument("--reps", type=int, default=1)
    ap.add_argument("--first-rep", type=int, default=1, help="start at this round (to finish a run begun elsewhere)")
    a = ap.parse_args()
    check_ontology(a.harness)
    for rep in range(a.first_rep, a.reps + 1):
        for q in load_questions(a.questions):
            r = run_one(a.model, a.harness, q, rep)
            s = r.get("submission") or {}
            print(f"{a.model} {a.harness} {q['id']} r{rep}: {r['seconds']}s, {r['n_tool_calls']} tools, "
                  f"status={s.get('status')} value={str(s.get('value'))[:60]!r} {r.get('error') or ''}", flush=True)


if __name__ == "__main__":
    main()
