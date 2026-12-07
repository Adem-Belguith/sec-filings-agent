"""Kaggle runner: the same benchmark on Kaggle's free GPUs (2 x T4), one Ollama server per GPU.

Inputs (Kaggle datasets attached to the notebook):
  sec-agent-data   sec.sql.gz (pg_dump of the SEC tables, plain SQL) and ontology_sql_attributes.json
                   (the certified SQL attributes exported from Auto Ontology, which does not run here)
  sec-agent-code   the repo's src/, harnesses/, questions/ and ollama/ folders

Set JOBS below. Results go to /kaggle/working/runs, in the same layout as on the laptop,
so `python src/score.py` scores them after download.
"""

import os
import subprocess
import time
from pathlib import Path

# jobs run one after another, each split over the GPUs: (harness, question ids, first round, last round)
JOBS = [
    ("T", "P02,P03,P04,P05,P06,P07,P08,C01,C03,C04,C05,C06,C07,C08,A01,A02,A04,A05,A06,U01,U02,U04,U05,M02,M03,M04,M05,X01,X02,X03,X04,X06,X07,X08,X09,X10,X11,N01,N02,N03,N04,N05,N06,N07,N08,N09,N10,N11", 3, 3),   # round 3 of the business-tools test, for the questions the laptop did not reach
    ("H0", "A05,N09,M02,M03,C04,C05,N06,L05,L07,L09,L12,L15,N02,X02,X03,X06,X11,N03,N05,P04,N10,U01", 1, 1),  # bare baseline on the 22-question sample
]

REPO = Path("/kaggle/working/repo")
for x in Path("/kaggle/input").rglob("*"):
    print(x, flush=True)
DUMP = next(x for x in Path("/kaggle/input").rglob("sec.sql*") if x.is_file())  # Kaggle may unpack the .gz itself
DATA = next(Path("/kaggle/input").rglob("ontology_sql_attributes.json")).parent
PG_PASS = "agent-readonly"


def sh(cmd: str, **kw):
    print("+", cmd, flush=True)
    subprocess.run(cmd, shell=True, check=True, **kw)


# 1. Postgres with the SEC tables and the read-only agent role, as on the laptop
sh("apt-get -qq update && apt-get -qq install -y postgresql > /dev/null")
sh("service postgresql start")
sh("""su postgres -c "psql -q -c \\"CREATE DATABASE sec\\"" """)
sh(f"{'gunzip -c' if DUMP.suffix == '.gz' else 'cat'} {DUMP} | su postgres -c 'psql -q -d sec' > /dev/null")  # plain SQL: any Postgres version
sh("""su postgres -c "psql -d sec -tc 'select count(*) from num'" """)  # expect 350144
sh(f"""su postgres -c "psql -q -d sec -c \\"CREATE ROLE agent LOGIN PASSWORD '{PG_PASS}';
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO agent;
   ALTER ROLE agent SET default_transaction_read_only = on; ALTER ROLE agent SET statement_timeout = '30s';\\"" """)

# 2. The code, with the settings files it expects
zips = list(Path("/kaggle/input").rglob("code.zip"))
if zips:
    sh(f"rm -rf {REPO} && mkdir -p {REPO} && cd {REPO} && unzip -q {zips[0]}")
else:  # Kaggle unpacked the zip itself
    code = next(Path("/kaggle/input").rglob("sec_server.py")).parents[1]
    sh(f"rm -rf {REPO} && cp -r {code} {REPO}")
(REPO / ".env").write_text(f"AGENT_PG_PASSWORD={PG_PASS}\nAUTO_ONTOLOGY_API_URL=http://unused\nAUTO_ONTOLOGY_API_TOKEN=unused\n"
                           f"AO_SNAPSHOT={DATA}/ontology_sql_attributes.json\n")
(REPO / "external/auto-ontology").mkdir(parents=True, exist_ok=True)
(REPO / "external/auto-ontology/.env").write_text("POSTGRES_PORT=5432\n")
sh("pip install -q 'mcp==2.3.0' 'psycopg[binary]' requests pandas")
sh("nvidia-smi --query-gpu=name,memory.total --format=csv")

# 3. Ollama: one server per GPU
sh("apt-get -qq install -y zstd pciutils lshw > /dev/null")  # the Ollama installer unpacks .tar.zst
sh("curl -fsSL https://ollama.com/install.sh | sh")
n_gpu = max(1, subprocess.run("nvidia-smi -L", shell=True, capture_output=True, text=True).stdout.count("GPU "))
PORTS = [11434 + i for i in range(n_gpu)]
print("GPUs:", n_gpu, flush=True)
servers = []
for gpu, port in enumerate(PORTS):
    env = {**os.environ, "CUDA_VISIBLE_DEVICES": str(gpu), "OLLAMA_HOST": f"127.0.0.1:{port}"}
    servers.append(subprocess.Popen(["ollama", "serve"], env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
time.sleep(5)
sh("OLLAMA_HOST=127.0.0.1:11434 ollama pull qwen3.5:4b")
for port in PORTS:
    sh(f"OLLAMA_HOST=127.0.0.1:{port} ollama create qwen3.5-4b-32k -f {REPO}/ollama/Modelfile")

# 4. Each job: split its questions over the GPUs and run the parts at once
for harness, qids, first, last in JOBS:
    ids = qids.split(",")
    parts = [ids[i::n_gpu] for i in range(n_gpu)]
    procs = []
    for part, port in zip(parts, PORTS):
        env = {**os.environ, "OLLAMA_URL": f"http://127.0.0.1:{port}/v1/chat/completions", "PYTHONIOENCODING": "utf-8"}
        log = open(f"/kaggle/working/run_{port}.log", "a")
        procs.append(subprocess.Popen(["python", "src/run_open.py", "--harness", harness, "--questions", ",".join(part),
                                       "--first-rep", str(first), "--reps", str(last)],
                                      cwd=REPO, env=env, stdout=log, stderr=subprocess.STDOUT))
    for p in procs:
        p.wait()
sh(f"cp -r {REPO}/runs /kaggle/working/runs")
sh("cd /kaggle/working && zip -qr runs.zip runs run_*.log")  # one file to download
for port in PORTS:
    print(open(f"/kaggle/working/run_{port}.log").read()[-3000:])
