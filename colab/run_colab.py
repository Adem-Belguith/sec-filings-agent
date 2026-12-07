"""Colab runner: the same benchmark as kaggle/run_kaggle.py, on Colab's free T4 (one GPU).

Chunks come from chunks.json (written by colab/build.py). The notebook calls setup() once, then run_chunk() for
each chunk. Each chunk ends with a zip (/content/part_<name>.zip) to download from the Files panel, so a dropped
Colab session only loses the chunk in progress. Results keep the laptop's layout, so `python src/score.py` scores them after unzipping.
"""

import json
import os
import subprocess
import time
from pathlib import Path

IN = Path("/content/in")
CHUNKS = json.loads((IN / "chunks.json").read_text())  # name -> [[harness, ids, first round, last round]]

WORK = Path("/content")
REPO = WORK / "repo"
DUMP = IN / "sec.sql.gz"
PG_PASS = "agent-readonly"
PORTS = [11434]


def sh(cmd: str, **kw):
    print("+", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True, **kw)


def setup():
    # 1. Postgres with the SEC tables and the read-only agent role, as on the laptop
    sh("apt-get -qq update > /dev/null && apt-get -qq install -y postgresql zstd pciutils lshw zip > /dev/null")
    sh("service postgresql start")
    sh("""su postgres -c "psql -q -c \\"DROP DATABASE IF EXISTS sec\\"" """)
    sh("""su postgres -c "psql -q -c \\"CREATE DATABASE sec\\"" """)
    sh(f"gunzip -c {DUMP} | su postgres -c 'psql -q -d sec' > /dev/null")  # plain SQL: any Postgres version
    print(subprocess.run("""su postgres -c "psql -d sec -tc 'select count(*) from num'" """, shell=True,
                         capture_output=True, text=True).stdout.strip(), "rows in num (expect 350144)", flush=True)
    subprocess.run(f"""su postgres -c "psql -q -c \\"CREATE ROLE agent LOGIN PASSWORD '{PG_PASS}'\\"" """, shell=True)  # fails harmlessly on a rerun
    sh(f"""su postgres -c "psql -q -d sec -c \\"GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent;
       ALTER ROLE agent SET default_transaction_read_only = on; ALTER ROLE agent SET statement_timeout = '30s';\\"" """)

    # 2. The code, with the settings files it expects
    sh(f"rm -rf {REPO} && mkdir -p {REPO} && cd {REPO} && unzip -q {IN}/code.zip")
    (REPO / ".env").write_text(f"AGENT_PG_PASSWORD={PG_PASS}\nAUTO_ONTOLOGY_API_URL=http://unused\nAUTO_ONTOLOGY_API_TOKEN=unused\n"
                               f"AO_SNAPSHOT={IN}/ontology_sql_attributes.json\n")
    (REPO / "external/auto-ontology").mkdir(parents=True, exist_ok=True)
    (REPO / "external/auto-ontology/.env").write_text("POSTGRES_PORT=5432\n")
    sh("pip install -q 'mcp==2.3.0' 'psycopg[binary]' requests pandas")
    sh("nvidia-smi --query-gpu=name,memory.total --format=csv")

    # 3. Ollama on the one GPU
    sh("curl -fsSL https://ollama.com/install.sh | sh > /dev/null")
    env = {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{PORTS[0]}"}
    subprocess.Popen(["ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    time.sleep(5)
    sh(f"OLLAMA_HOST=127.0.0.1:{PORTS[0]} ollama pull qwen3.5:4b > /dev/null")
    sh(f"OLLAMA_HOST=127.0.0.1:{PORTS[0]} ollama create qwen3.5-4b-32k -f {REPO}/ollama/Modelfile > /dev/null")
    print("SETUP DONE", flush=True)


def run_chunk(name: str) -> str:
    """Runs one chunk, printing each question as it finishes, and returns the path of its zip."""
    log = WORK / f"run_{name}.log"
    seen = 0
    for harness, ids, first, last in CHUNKS[name]:
        env = {**os.environ, "OLLAMA_URL": f"http://127.0.0.1:{PORTS[0]}/v1/chat/completions",
               "PYTHONIOENCODING": "utf-8", "PYTHONUNBUFFERED": "1"}
        p = subprocess.Popen(["python", "src/run_open.py", "--harness", harness, "--questions", ",".join(ids),
                              "--first-rep", str(first), "--reps", str(last)],
                             cwd=REPO, env=env, stdout=open(log, "a"), stderr=subprocess.STDOUT)
        while True:
            done = p.poll() is not None
            text = log.read_text(errors="replace") if log.exists() else ""
            if len(text) > seen:
                print(text[seen:], end="", flush=True)
                seen = len(text)
            if done:
                break
            time.sleep(15)
    out = WORK / f"part_{name}.zip"
    sh(f"cd {REPO} && rm -f {out} && zip -qr {out} runs {log}")
    print(f"CHUNK {name} DONE", flush=True)
    return str(out)
