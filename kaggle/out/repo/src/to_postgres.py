"""Copy data/sec.duckdb into the Postgres database 'sec' that Auto Ontology catalogues.

Column names stay as SEC publishes them. Types follow SEC's readme: dates stay as yyyymmdd text,
counts and flags become integers, amounts become numeric. No comments, labels or renames are added:
the meaning of each column is exactly as hard to find as in SEC's own files.
"""

import io
from pathlib import Path

import duckdb
import psycopg

ROOT = Path(__file__).resolve().parents[1]
AO = dict(l.split("=", 1) for l in (ROOT / "external/auto-ontology/.env").read_text().splitlines() if "=" in l)
DSN = f"host=localhost port={AO['POSTGRES_PORT']} user={AO['POSTGRES_USER']} password={AO['POSTGRES_PASSWORD']} dbname=sec"

INT = {"sub": ["cik", "sic", "ein", "wksi", "fy", "prevrpt", "detail", "nciks"],
       "num": ["qtrs"], "pre": ["report", "line", "inpth", "negating"], "tag": ["custom", "abstract"]}
NUMERIC = {"num": ["value"]}


def main():
    duck = duckdb.connect(str(ROOT / "data/sec.duckdb"), read_only=True)
    with psycopg.connect(DSN, autocommit=True) as pg:
        for table in ("sub", "tag", "num", "pre"):
            cols = [r[0] for r in duck.execute(f"describe {table}").fetchall()]
            typed = [f"{c} {'integer' if c in INT.get(table, []) else 'numeric(28,4)' if c in NUMERIC.get(table, []) else 'text'}" for c in cols]
            pg.execute(f"drop table if exists {table}")
            pg.execute(f"create table {table} ({', '.join(typed)})")
            df = duck.execute(f"select * from {table}").df()
            buf = io.StringIO()
            df.to_csv(buf, index=False, header=False)
            buf.seek(0)
            with pg.cursor().copy(f"copy {table} from stdin with (format csv)") as cp:
                while chunk := buf.read(1 << 20):
                    cp.write(chunk)
            print(table, pg.execute(f"select count(*) from {table}").fetchone()[0])
        # the agent's read-only login (created once, see docs) loses access when a table is recreated
        if pg.execute("select 1 from pg_roles where rolname = 'agent'").fetchone():
            pg.execute("grant select on all tables in schema public to agent")


if __name__ == "__main__":
    main()
