"""MCP tool server the agent uses. Layers are switched on with the LAYERS environment variable.

  base      list_tables, run_sql (read-only login), submit_answer
  ontology  Auto Ontology's read tools, over its REST API (its own MCP server needs an interactive OAuth sign-in)
  checks    run_sql adds a warning when a query reads num.value without fixing qtrs, coreg and segments
  guard     the same rule, enforced: such a query is refused

The server never exposes files, so the agent cannot see questions or gold answers.
"""

import json
import os
import re
from pathlib import Path

import psycopg
import requests
from mcp.server.mcpserver import MCPServer

ROOT = Path(__file__).resolve().parents[1]
ENV = dict(l.split("=", 1) for l in (ROOT / ".env").read_text().splitlines() if "=" in l)
AO_ENV = dict(l.split("=", 1) for l in (ROOT / "external/auto-ontology/.env").read_text().splitlines() if "=" in l)
DSN = f"host=localhost port={AO_ENV['POSTGRES_PORT']} user=agent password={ENV['AGENT_PG_PASSWORD']} dbname=sec"
LAYERS = set(os.environ.get("LAYERS", "base").split(","))
SUBMIT_PATH = os.environ.get("SUBMIT_PATH")
MAX_ROWS = 60

server = MCPServer("sec")


def _sql_rows(query: str) -> tuple[list[str], list[tuple]]:
    with psycopg.connect(DSN) as c, c.cursor() as cur:
        cur.execute(query)
        return [d.name for d in cur.description], cur.fetchmany(MAX_ROWS + 1)


def _lint(query: str) -> str | None:
    """The one rule behind most wrong answers on this data: a value in num is only one fact once
    qtrs (the period length), coreg (whole company or not) and segments (total or breakdown) are fixed."""
    s = query.lower()
    if not re.search(r"\bnum\b", s) or not re.search(r"\bvalue\b", s):
        return None
    missing = [c for c in ("qtrs", "coreg", "segments") if not re.search(rf"\b{c}\b", s)]
    if not missing:
        return None
    return (f"This query reads num.value without a condition on {', '.join(missing)}. "
            "Without them the same fact can appear several times: as a quarter and a year (qtrs), "
            "for a subsidiary as well as the whole company (coreg), and in breakdowns (segments).")


@server.tool()
def list_tables() -> str:
    """List the tables in the database with their columns and row counts."""
    cols, rows = _sql_rows("""select c.table_name, string_agg(c.column_name || ' ' || c.data_type, ', ' order by c.ordinal_position)
                              from information_schema.columns c where c.table_schema = 'public'
                              group by c.table_name order by c.table_name""")
    out = []
    for t, c in rows:
        n = _sql_rows(f"select count(*) from {t}")[1][0][0]
        out.append(f"{t} ({n} rows): {c}")
    return "\n".join(out)


@server.tool()
def run_sql(query: str) -> str:
    """Run one read-only SQL query (Postgres) and return up to 60 rows."""
    if not re.match(r"\s*(with|select)\b", query, re.I):
        return "Only SELECT queries (optionally starting with WITH) are allowed."
    warning = _lint(query) if LAYERS & {"checks", "guard"} else None
    if warning and "guard" in LAYERS:
        return "REFUSED. " + warning + " Add these conditions and run the query again."
    try:
        cols, rows = _sql_rows(query)
    except psycopg.Error as e:
        return f"SQL error: {str(e).strip()[:500]}"
    more = len(rows) > MAX_ROWS
    lines = [" | ".join(cols)] + [" | ".join("NULL" if v is None else str(v)[:200] for v in r) for r in rows[:MAX_ROWS]]
    text = "\n".join(lines) + (f"\n... more than {MAX_ROWS} rows; refine the query." if more else f"\n({len(rows)} rows)")
    return (f"WARNING: {warning}\n\n" if warning else "") + text


@server.tool()
def submit_answer(answer: str, status: str, value: str | None = None, unit: str | None = None,
                  interpretation: str | None = None) -> str:
    """Submit the final answer. Call it exactly once, at the end.

    answer: the answer in one to three sentences.
    status: "answered", "asked_for_clarification", or "cannot_answer".
    value: the main number or name(s), if any (for several names, separate them with ";").
    unit: the unit of value, for example "USD billions", "USD per share", "percent".
    interpretation: how you read the question, if it could be read more than one way.
    """
    rec = {"answer": answer, "status": status, "value": value, "unit": unit, "interpretation": interpretation}
    if SUBMIT_PATH:
        Path(SUBMIT_PATH).write_text(json.dumps(rec, indent=2, ensure_ascii=False), encoding="utf-8")
    return "Answer recorded."


AO, AOH = ENV["AUTO_ONTOLOGY_API_URL"], {"x-api-key": ENV["AUTO_ONTOLOGY_API_TOKEN"]}


def _ao(method: str, path: str, **kw) -> str:
    try:
        r = requests.request(method, AO + path, headers=AOH, timeout=120, **kw)
        return r.text[:12000]
    except requests.RequestException as e:
        return json.dumps({"error": str(e)})


if "ontology" in LAYERS:

    @server.tool()
    def search_terms(query: str = "") -> str:
        """List or search the glossary terms. Terms are the concepts compiled over the database, each mapped to
        columns (get_term_columns) and reviewed SQL (get_term_sql_attributes). The search matches term NAMES only
        (substring, case-insensitive), not their descriptions: an empty query lists every term. If nothing
        matches, all terms are returned."""
        res = _ao("GET", "/api/terms", params={"query": query, "limit": 50})
        try:
            body = json.loads(res)
            terms = (body.get("data", body) or {}).get("terms")
        except (ValueError, AttributeError):
            return res
        if query and not terms:  # Auto Ontology filters on names only; say so and show what exists
            return (f"No term name contains '{query}' (the search matches names, not descriptions). All terms:\n"
                    + _ao("GET", "/api/terms", params={"query": "", "limit": 50}))
        return res

    @server.tool()
    def get_term(term_id: str) -> str:
        """Fetch one glossary term: its description, synonyms and related terms."""
        return _ao("GET", f"/api/terms/{term_id}")

    @server.tool()
    def get_term_columns(term_id: str) -> str:
        """List the table columns a glossary term maps to, with what each column means."""
        return _ao("GET", f"/api/terms/{term_id}/column-attributes")

    @server.tool()
    def get_term_sql_attributes(term_id: str) -> str:
        """List the reviewed SQL expressions (metrics) defined under a term. Prefer reusing one of these
        over inventing the logic yourself."""
        return _ao("GET", f"/api/terms/{term_id}/sql-attributes")

    @server.tool()
    def get_sql_attribute(attr_id: str) -> str:
        """Fetch one SQL attribute: its expression, the term it belongs to and what it is for."""
        return _ao("GET", f"/api/sql-attributes/{attr_id}")

    @server.tool()
    def check_answerable(question: str) -> str:
        """Grade how well the glossary covers the entities in a question."""
        return _ao("POST", "/api/question-entity-coverage", json={"question": question})


if "facts" in LAYERS:
    # Business tools compiled from the certified ontology: the house definitions ('Total revenue', 'Net income')
    # are read from Auto Ontology at start-up, not written again here. One value per fact = the latest filing.
    def _attr_sql() -> dict[str, str]:
        if ENV.get("AO_SNAPSHOT"):  # where Auto Ontology cannot run (Kaggle): its certified SQL attributes, exported
            return {k: v["expression"] for k, v in json.loads(Path(ENV["AO_SNAPSHOT"]).read_text(encoding="utf-8")).items()}
        d = lambda x: x.get("data", x) if isinstance(x, dict) else x
        out = {}
        for t in d(json.loads(_ao("GET", "/api/terms", params={"query": "", "limit": 50})))["terms"]:
            for a in d(json.loads(_ao("GET", f"/api/terms/{t['id']}/sql-attributes"))) or []:
                out[a["name"]] = a.get("expression") or a.get("sql")
        return out

    ATTR = _attr_sql()
    MEASURES = {"revenue": ATTR["Total revenue"], "net income": ATTR["Net income"]}

    def _base(measure: str) -> tuple[str, tuple]:
        m = measure.strip().lower().replace("_", " ")
        if m in MEASURES:
            return MEASURES[m], ()
        return "SELECT n.* FROM public.num n WHERE n.coreg IS NULL AND n.segments IS NULL AND n.tag = %s", (measure.strip(),)

    def _rows(query: str, params: tuple = ()) -> list[dict]:
        with psycopg.connect(DSN) as c, c.cursor() as cur:
            cur.execute(query, params)
            cols = [x.name for x in cur.description]
            return [dict(zip(cols, r)) for r in cur.fetchall()]

    def _company(company: str) -> tuple[int | None, str]:
        """A cik from a name or cik; matches any name the company has filed under."""
        if str(company).strip().isdigit():
            return int(company), ""
        rows = _rows("""SELECT cik, (array_agg(name ORDER BY filed DESC))[1] AS name FROM public.sub
                        WHERE name ILIKE %s GROUP BY cik""", (f"%{company.strip()}%",))
        if len(rows) == 1:
            return rows[0]["cik"], ""
        if not rows:
            return None, f"No company name contains '{company}'. Use find_company with a shorter name."
        return None, "Several companies match: " + "; ".join(f"{r['name']} (cik {r['cik']})" for r in rows) + ". Pass the cik."

    def _ym(period: str) -> str:
        digits = re.sub(r"\D", "", period or "")
        return digits[:6]

    def _fmt(v, uom: str) -> str:
        v = float(v)
        if uom == "USD" and abs(v) >= 1e5:
            return f"{v / 1e9:,.3f} USD billions"
        return f"{v:,.4g} {uom}"

    def _facts(measure: str, cik: int | None, ym: str = "", qtrs: int | None = None) -> list[dict]:
        base, p = _base(measure)
        where, params = ["s.form LIKE '10-%%'"], list(p)
        if cik is not None:
            where.append("s.cik = %s"); params.append(cik)
        if ym:
            where.append("f.ddate LIKE %s"); params.append(ym + "%")
        if qtrs is not None:
            where.append("f.qtrs = %s"); params.append(qtrs)
        return _rows(f"""WITH f AS ({base})
            SELECT * FROM (
              SELECT s.cik, s.name, s.form, s.filed, s.fye, f.tag, f.ddate, f.qtrs, f.uom, f.value,
                     row_number() OVER w AS rn, min(f.value) OVER w2 AS lo, max(f.value) OVER w2 AS hi,
                     string_agg(s.form || ' filed ' || s.filed || ': ' || f.value, '; ') OVER w2 AS all_values
              FROM f JOIN public.sub s ON s.adsh = f.adsh WHERE {' AND '.join(where)}
              WINDOW w AS (PARTITION BY s.cik, f.ddate, f.qtrs, f.uom ORDER BY s.filed DESC, s.adsh DESC),
                     w2 AS (PARTITION BY s.cik, f.ddate, f.qtrs, f.uom)) x
            WHERE rn = 1 ORDER BY ddate DESC, qtrs DESC""", tuple(params))

    LENGTH = {0: "point in time", 1: "3 months", 2: "6 months", 3: "9 months", 4: "12 months"}

    def _line(r: dict) -> str:
        s = (f"{r['name']}: {_fmt(r['value'], r['uom'])}, period ending {r['ddate']} ({LENGTH.get(r['qtrs'], r['qtrs'])}), "
             f"tag {r['tag']}, from {r['form']} filed {r['filed']}")
        if r["lo"] != r["hi"]:
            s += f". Filings disagree (an amendment or restatement): {r['all_values']}"
        return s

    @server.tool()
    def find_company(name: str) -> str:
        """Find a company by part of its name. Returns its cik, the names it filed under, its fiscal year end (MMDD)
        and how many filings the database holds."""
        rows = _rows("""SELECT cik, string_agg(DISTINCT name, ' / ') AS names, (array_agg(fye ORDER BY filed DESC))[1] AS fye,
                        count(*) AS filings FROM public.sub WHERE name ILIKE %s GROUP BY cik""", (f"%{name.strip()}%",))
        return "\n".join(f"cik {r['cik']}: {r['names']}, fiscal year ends {r['fye']}, {r['filings']} filings" for r in rows) \
            or f"No company name contains '{name}'."

    @server.tool()
    def search_measures(text: str) -> str:
        """Find the tag to use for a measure other than revenue and net income (for example 'total assets', 'cash',
        'earnings per share'). Returns tags whose name or label contains the text, most widely reported first."""
        # all the words in order, or only the last one ('total assets' must also find the tag Assets)
        pats = [f"%{'%'.join(text.split())}%", f"%{text.split()[-1]}%"] if text.split() else ["%"]
        rows = _rows("""SELECT n.tag, max(t.tlabel) AS label, count(DISTINCT s.cik) AS companies FROM public.num n
                        JOIN public.sub s ON s.adsh = n.adsh LEFT JOIN public.tag t ON t.tag = n.tag AND t.version = n.version
                        WHERE (n.tag ILIKE ANY(%s) OR t.tlabel ILIKE ANY(%s)) AND n.coreg IS NULL AND n.segments IS NULL
                        GROUP BY n.tag ORDER BY companies DESC LIMIT 12""", (pats, pats))
        return "\n".join(f"{r['tag']} ({r['label']}): reported by {r['companies']} companies" for r in rows) or "No tag found."

    @server.tool()
    def get_fact(company: str, measure: str, period_end: str = "", months: int | None = None) -> str:
        """One company's value for a measure, one value per period (from the latest filing; company total only).

        company: name or cik. measure: 'revenue' or 'net income' (house definitions, the same for every company),
        or a tag from search_measures (e.g. Assets). period_end: year and month the period ends, e.g. '2025-09';
        leave empty to list the most recent periods. months: 12 = full year, 9 / 6 = year to date, 3 = one quarter,
        0 = balance sheet value (point in time). Only reported values are returned: annual reports carry no
        separate fourth-quarter value."""
        cik, err = _company(company)
        if err:
            return err
        q = {12: 4, 9: 3, 6: 2, 3: 1, 0: 0}.get(months) if months is not None else None
        rows = _facts(measure, cik, _ym(period_end), q)
        if not rows:
            return "No value found. Check the measure (search_measures) or list the periods by leaving period_end empty."
        return "\n".join(_line(r) for r in rows[:15])

    @server.tool()
    def rank_companies(measure: str, year: int, months: int = 12, fiscal_year_end: str = "", compare_year: int | None = None) -> str:
        """Every company's value for a measure in the fiscal year (or balance sheet date) ending in calendar `year`,
        highest first. measure: 'revenue', 'net income' or a tag. months: 12 = full year, 0 = balance sheet value.
        fiscal_year_end: e.g. '1231' to keep only companies whose fiscal year ends 31 December.
        compare_year: also show each company's value for that earlier year and the % change."""
        q = {12: 4, 0: 0}.get(months, 4)

        def by_company(y: int) -> dict:
            out = {}
            for r in _facts(measure, None, str(y), q):  # rows come latest period first
                if (not fiscal_year_end or r["fye"] == fiscal_year_end) and r["cik"] not in out:
                    out[r["cik"]] = r
            return out
        cur = by_company(year)
        old = by_company(compare_year) if compare_year else {}
        lines = []
        for r in sorted(cur.values(), key=lambda r: -float(r["value"])):
            s = f"{r['name']}: {_fmt(r['value'], r['uom'])} (period ending {r['ddate']})"
            if compare_year:
                o = old.get(r["cik"])
                s += (f"; {compare_year}: {_fmt(o['value'], o['uom'])}, change {100 * (float(r['value']) / float(o['value']) - 1):+.2f}%"
                      if o and float(o["value"]) else f"; no {compare_year} value")
            lines.append(s)
        return f"{len(lines)} companies.\n" + "\n".join(lines) if lines else "No values found."

    @server.tool()
    def list_filings(company: str, period_end: str = "") -> str:
        """A company's filings (10-K, 10-Q and amendments ending in /A): period, filing date, and whether a later
        amendment replaced it."""
        cik, err = _company(company)
        if err:
            return err
        sup = ATTR["Superseded filing"]
        rows = _rows(f"""SELECT s.form, s.period, s.filed, s.adsh, s.adsh IN (SELECT adsh FROM ({sup}) x) AS superseded
                         FROM public.sub s WHERE s.cik = %s AND s.form LIKE '10-%%' AND s.period LIKE %s ORDER BY s.period DESC, s.filed""",
                     (cik, _ym(period_end) + "%"))
        return "\n".join(f"{r['form']} for period {r['period']}, filed {r['filed']}{', replaced by a later amendment' if r['superseded'] else ''}"
                         for r in rows[:30]) or "No filings found."


if __name__ == "__main__":
    server.run("stdio")
