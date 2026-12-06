"""Load the SEC Financial Statement Data Sets (data/raw/<quarter>/) for the chosen companies into data/sec.duckdb.

Tables keep SEC's own names and columns (sub, num, tag, pre): the raw form is the point of the project.
Only filings by the companies in COMPANIES are kept, and only tags those filings use.
"""

import duckdb
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RAW = (ROOT / "data/raw").as_posix()

COMPANIES = {  # cik: name, as SEC lists them
    320193: "Apple", 789019: "Microsoft", 1045810: "NVIDIA", 1018724: "Amazon", 1652044: "Alphabet",
    1326801: "Meta", 1318605: "Tesla", 104169: "Walmart", 320187: "Nike", 1341439: "Oracle",
    909832: "Costco", 80424: "Procter & Gamble", 858877: "Cisco", 19617: "JPMorgan Chase", 34088: "Exxon Mobil",
    200406: "Johnson & Johnson", 21344: "Coca-Cola", 77476: "PepsiCo", 63908: "McDonald's", 1744489: "Disney",
    1065280: "Netflix", 50863: "Intel", 2488: "AMD", 1730168: "Broadcom", 1108524: "Salesforce",
    796343: "Adobe", 354950: "Home Depot", 27419: "Target", 829224: "Starbucks", 12927: "Boeing",
    18230: "Caterpillar", 78003: "Pfizer", 310158: "Merck", 1551152: "AbbVie", 731766: "UnitedHealth",
    1403161: "Visa", 1141391: "Mastercard", 93410: "Chevron", 1467858: "General Motors", 37996: "Ford",
    732717: "AT&T", 732712: "Verizon", 1166691: "Comcast", 51143: "IBM", 804328: "Qualcomm",
    723125: "Micron", 1048911: "FedEx", 1090727: "UPS", 315189: "Deere", 60667: "Lowe's",
    40704: "General Mills", 1001250: "Estee Lauder", 1067983: "Berkshire Hathaway",
    7084: "Archer-Daniels-Midland", 910073: "Flagstar Financial (formerly New York Community Bancorp)", 1158449: "Advance Auto Parts",
}


def main():
    out = ROOT / "data/sec.duckdb"
    out.unlink(missing_ok=True)
    c = duckdb.connect(str(out))
    # Some segment labels are quoted and contain tabs, so the reader must honour quotes.
    opts = "delim='\t', header=true, quote='\"', escape='\"', all_varchar=true"
    ciks = ",".join(f"'{k}'" for k in COMPANIES)
    c.execute(f"create table sub as select * exclude (filename) from read_csv('{RAW}/*/sub.txt', {opts}, filename=true) where cik in ({ciks})")
    c.execute(f"create table num as select n.* from read_csv('{RAW}/*/num.txt', {opts}) n semi join sub using (adsh)")
    c.execute(f"create table pre as select p.* from read_csv('{RAW}/*/pre.txt', {opts}) p semi join sub using (adsh)")
    c.execute(f"""create table tag as select distinct on (t.tag, t.version) t.* from read_csv('{RAW}/*/tag.txt', {opts}) t
                  semi join (select distinct tag, version from num) u using (tag, version)""")
    for t in ("sub", "num", "pre", "tag"):
        print(t, c.execute(f"select count(*) from {t}").fetchone()[0])
    print("companies found:", c.execute("select count(distinct cik) from sub").fetchone()[0], "of", len(COMPANIES))


if __name__ == "__main__":
    main()
