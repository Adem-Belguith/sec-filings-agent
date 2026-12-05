"""Connection to the Postgres 'sec' database (the one the agent and Auto Ontology both read)."""

from pathlib import Path

import pandas as pd
import psycopg

ROOT = Path(__file__).resolve().parents[1]
_AO = dict(l.split("=", 1) for l in (ROOT / "external/auto-ontology/.env").read_text().splitlines() if "=" in l)
DSN = f"host=localhost port={_AO['POSTGRES_PORT']} user={_AO['POSTGRES_USER']} password={_AO['POSTGRES_PASSWORD']} dbname=sec"


def q(sql: str, params=None) -> pd.DataFrame:
    with psycopg.connect(DSN) as c, c.cursor() as cur:
        cur.execute(sql, params)
        return pd.DataFrame(cur.fetchall(), columns=[d.name for d in cur.description])
