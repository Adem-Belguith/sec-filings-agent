"""The 50 test questions and their gold answers -> questions/questions.json.

Every gold value is computed here from the Postgres 'sec' database with an explicit query, so it can be
re-derived and checked. Key values are also checked against the companies' published reports
(see docs/gold-checks.md). The agent never sees this file: gold answers are for scoring only.

Kinds
  lookup       one number; the wording is clear, the trap is inside the data
  period       needs period arithmetic (single quarter, Q4 = year minus 9 months, calendar year)
  compare      across companies; needs one consistent definition
  ambiguous    more than one fair reading; the answer must state which one it used
  unanswerable the data cannot answer it; the right answer says so
  amendment    restated or renamed filings
"""

import json
from pathlib import Path

from load_sec import COMPANIES
from pg import ROOT, q

B = 1e9


def one(sql: str) -> float:
    df = q(sql)
    if len(df) != 1:
        raise ValueError(f"expected one row, got {len(df)}:\n{df}\n{sql}")
    return float(df.iloc[0, 0])


def fact(cik: int, tag: str, ddate: str, qtrs: int, form_like: str = "10-%", uom: str = "USD", segments: str | None = None) -> float:
    """One consolidated value, taken from the most recent filing that reports it."""
    seg = "n.segments is null" if segments is None else f"n.segments = '{segments}'"
    return one(f"""select n.value from num n join sub s using (adsh)
                   where s.cik = {cik} and s.form like '{form_like}' and n.tag = '{tag}' and n.ddate = '{ddate}'
                     and n.qtrs = {qtrs} and n.uom = '{uom}' and n.coreg is null and {seg}
                   order by s.filed desc limit 1""")


REV = "RevenueFromContractWithCustomerExcludingAssessedTax"
CIK = dict(apple=320193, microsoft=789019, nvidia=1045810, amazon=1018724, alphabet=1652044, tesla=1318605,
           walmart=104169, nike=320187, costco=909832, pg=80424, jpm=19617, chevron=93410, disney=1744489,
           berkshire=1067983, adm=7084, flagstar=910073, advance=1158449, netflix=1065280, starbucks=829224,
           intel=50863, meta=1326801)


def house_revenue(cik_sql: str = "true", ddate_sql: str = "true") -> str:
    """House definition of total revenue: Revenues if reported, else revenue from contracts, else (banks)
    revenue net of interest expense. Full year, consolidated, no breakdown, latest filing that reports it."""
    return f"""
    with v as (
      select s.cik, s.name, n.ddate, n.tag, n.value, s.filed,
             case n.tag when 'Revenues' then 1 when '{REV}' then 2 when 'RevenuesNetOfInterestExpense' then 3 end pref
      from num n join sub s using (adsh)
      where s.form like '10-K%' and n.qtrs = 4 and n.uom = 'USD' and n.coreg is null and n.segments is null
        and n.tag in ('Revenues', '{REV}', 'RevenuesNetOfInterestExpense') and ({cik_sql}) and ({ddate_sql}))
    select distinct on (cik, ddate) cik, name, ddate, tag, value from v order by cik, ddate, pref, filed desc"""


def name_of(cik) -> str:
    return COMPANIES[int(cik)]


def house_net_income(ddate_sql: str) -> str:
    """House definition of net income: NetIncomeLoss if reported, else ProfitLoss (Mastercard, Visa, Caterpillar,
    Broadcom and Estee Lauder use ProfitLoss). Full year, consolidated, latest annual filing."""
    return f"""
    with v as (
      select s.cik, n.value, s.filed, case n.tag when 'NetIncomeLoss' then 1 else 2 end pref
      from num n join sub s using (adsh)
      where s.form like '10-K%' and n.qtrs = 4 and n.uom = 'USD' and n.coreg is null and n.segments is null
        and n.tag in ('NetIncomeLoss', 'ProfitLoss') and ({ddate_sql}))
    select distinct on (cik) cik, value from v order by cik, pref, filed desc"""


def build() -> list[dict]:
    Q = []

    def add(qid, kind, question, gold, **kw):
        Q.append({"id": qid, "kind": kind, "question": question, "gold": gold, **kw})

    # ---------------- lookup ----------------
    add("L01", "lookup", "What was Apple's total revenue for its fiscal year that ended in September 2025?",
        {"value": fact(CIK["apple"], REV, "20250930", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="each value also appears as a prior-year comparison and in product, region and segment breakdowns")
    add("L02", "lookup", "What was Microsoft's net income for its fiscal year ended June 30, 2025?",
        {"value": fact(CIK["microsoft"], "NetIncomeLoss", "20250630", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="quarterly and year-to-date values of the same tag")
    add("L03", "lookup", "What was NVIDIA's revenue for the fiscal year that ended in January 2025 (NVIDIA calls it fiscal 2025)?",
        {"value": fact(CIK["nvidia"], "Revenues", "20250131", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="SEC labels that filing fy = 2024")
    add("L04", "lookup", "How much cash and cash equivalents did Amazon hold at December 31, 2024?",
        {"value": fact(CIK["amazon"], "CashAndCashEquivalentsAtCarryingValue", "20241231", 0) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="balance sheet value: qtrs = 0, not 4")
    add("L05", "lookup", "What was Tesla's diluted earnings per share for 2024?",
        {"value": fact(CIK["tesla"], "EarningsPerShareDiluted", "20241231", 4), "unit": "USD per share", "rel_tol": 0.01},
        trap="a per-share value stored with unit USD, like dollar amounts; quarterly EPS values exist too")
    add("L06", "lookup", "What were Walmart's total revenues (including membership and other income) for the fiscal year ended January 31, 2025?",
        {"value": fact(CIK["walmart"], "Revenues", "20250131", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="net sales is a separate, smaller figure")
    add("L07", "lookup", "How much revenue did Apple make from iPhone in its fiscal year ended September 2025?",
        {"value": fact(CIK["apple"], REV, "20250930", 4, segments="ProductOrService=IPhone;") / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="the value sits in a breakdown row (segments), not a tag of its own")
    add("L08", "lookup", "What was Archer-Daniels-Midland's total revenue for 2023?",
        {"value": fact(CIK["adm"], "Revenues", "20231231", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="reported in the 10-K, the 10-K/A and as a comparison in later 10-Ks: summing them doubles or triples it")
    add("L09", "lookup", "What was JPMorgan Chase's total net revenue for 2024?",
        {"value": fact(CIK["jpm"], "RevenuesNetOfInterestExpense", "20241231", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="banks use a different revenue tag")
    add("L10", "lookup", "What were Berkshire Hathaway's total assets at December 31, 2024?",
        {"value": fact(CIK["berkshire"], "Assets", "20241231", 0) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="co-registrant rows (subsidiaries) carry the same tag")
    add("L11", "lookup", "What were Procter & Gamble's net sales for the fiscal year ended June 30, 2025?",
        {"value": fact(CIK["pg"], "Revenues", "20250630", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="co-registrant rows; P&G tags net sales as Revenues")
    add("L12", "lookup", "What were Chevron's total revenues and other income for 2024?",
        {"value": fact(CIK["chevron"], "Revenues", "20241231", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="'sales and other operating revenues' is a different, smaller tag")
    add("L13", "lookup", "What was Nike's revenue for its fiscal year ended May 31, 2025?",
        {"value": fact(CIK["nike"], REV, "20250531", 4) / B, "unit": "USD billions", "rel_tol": 0.005})
    add("L14", "lookup", "What was Alphabet's total revenue for 2025?",
        {"value": fact(CIK["alphabet"], "Revenues", "20251231", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Alphabet changed its revenue tag in its 2025 report")
    add("L15", "lookup", "What was Apple's total revenue for its fiscal year 2022 (ended September 2022)?",
        {"value": fact(CIK["apple"], REV, "20220930", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="no fiscal 2022 filing is in the data, but later 10-Ks report it as a comparison: answerable")
    add("L16", "lookup", "What was Intel's net income or loss for 2024?",
        {"value": fact(CIK["intel"], "NetIncomeLoss", "20241231", 4) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="a loss: the sign matters")
    add("L17", "lookup", "How much did Meta spend on purchases of property and equipment in 2025?",
        {"value": fact(CIK["meta"], "PaymentsToAcquirePropertyPlantAndEquipment", "20251231", 4) / B, "unit": "USD billions", "rel_tol": 0.005})
    add("L18", "lookup", "What was Disney's revenue for its fiscal year ended September 2025?",
        {"value": fact(CIK["disney"], "Revenues", "20250930", 4) / B, "unit": "USD billions", "rel_tol": 0.005})

    # ---------------- period ----------------
    nv_fy = fact(CIK["nvidia"], "Revenues", "20250131", 4)
    nv_9m = fact(CIK["nvidia"], "Revenues", "20241031", 3)
    add("P01", "period", "What was NVIDIA's revenue in its fourth fiscal quarter, the three months ended January 2025?",
        {"value": (nv_fy - nv_9m) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="annual reports carry no Q4 value: Q4 = full year minus the 9-month year-to-date figure")
    ms = [fact(CIK["microsoft"], REV, "20240331", 1),
          fact(CIK["microsoft"], REV, "20240630", 4) - fact(CIK["microsoft"], REV, "20240331", 3),
          fact(CIK["microsoft"], REV, "20240930", 1), fact(CIK["microsoft"], REV, "20241231", 1)]
    add("P02", "period", "What was Microsoft's revenue for calendar year 2024 (January to December 2024)?",
        {"value": sum(ms) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Microsoft's fiscal year ends in June: add four quarters, one of them derived from the annual report")
    add("P03", "period", "What was Apple's revenue in the quarter that ended in December 2024?",
        {"value": fact(CIK["apple"], REV, "20241231", 1) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="ddate is rounded to month end; Apple calls it Q1 of fiscal 2025")
    add("P04", "period", "What was Amazon's revenue in the second quarter of 2025 (April to June)?",
        {"value": fact(CIK["amazon"], REV, "20250630", 1) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="the Q2 report has both the 3-month (qtrs = 1) and 6-month (qtrs = 2) values")
    add("P05", "period", "What was Tesla's revenue in the fourth quarter of 2024?",
        {"value": (fact(CIK["tesla"], REV, "20241231", 4) - fact(CIK["tesla"], REV, "20240930", 3)) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Q4 = full year minus 9 months")
    add("P06", "period", "What were Netflix's revenues for the first half of 2025?",
        {"value": fact(CIK["netflix"], "Revenues", "20250630", 2) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="the 6-month year-to-date value (qtrs = 2), not one quarter")
    add("P07", "period", "What was Starbucks' revenue in its fiscal fourth quarter, the three months ended September 2025?",
        {"value": (fact(CIK["starbucks"], "Revenues", "20250930", 4) - fact(CIK["starbucks"], "Revenues", "20250630", 3)) / B,
         "unit": "USD billions", "rel_tol": 0.005},
        trap="Q4 = full year minus 9 months; fiscal year ends in September")
    add("P08", "period", "What was Walmart's revenue (total revenues) in the three months ended October 31, 2025?",
        {"value": fact(CIK["walmart"], "Revenues", "20251031", 1) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Walmart's fiscal third quarter; 3-month and 9-month values both present")

    # ---------------- compare ----------------
    dec24 = q(house_revenue(ddate_sql="n.ddate = '20241231'")).sort_values("value", ascending=False)
    add("C01", "compare", "Among the companies whose fiscal year ends on December 31, which three had the highest total revenue in 2024? Give them in order.",
        {"list": dec24.cik.head(3).map(name_of).tolist(), "ordered": True},
        trap="revenue is tagged three different ways; one consistent definition is needed")
    ni = q(house_net_income("n.ddate = '20241231'"))
    ni["name"] = ni.cik.map(name_of)
    dec24["name"] = dec24.cik.map(name_of)
    add("C02", "compare", "Which companies reported a net loss for calendar year 2024 (fiscal year ended December 31, 2024)?",
        {"list": sorted(ni[ni.value < 0].name.tolist()), "ordered": False},
        trap="NetIncomeLoss also appears for quarters, segments and co-registrants; some companies tag net income as ProfitLoss")
    m = dec24.merge(ni.rename(columns={"value": "ni"})[["cik", "ni"]], on="cik")
    m["margin"] = m.ni / m.value
    top = m.sort_values("margin", ascending=False).iloc[0]
    add("C03", "compare", "Among the companies with a December 31 fiscal year end, which had the highest net profit margin (net income divided by total revenue) in 2024?",
        {"list": [name_of(top.cik)], "ordered": True, "value": float(top.margin) * 100, "unit": "percent", "rel_tol": 0.02},
        trap="needs one revenue and one net income definition for every company: Mastercard tags its net income as ProfitLoss")
    yrs = q(house_revenue())
    yrs["end_year"] = yrs.ddate.str[:4]
    a, b2 = yrs[yrs.end_year == "2024"], yrs[yrs.end_year == "2025"]
    g = a.merge(b2, on="cik", suffixes=("_24", "_25"))
    g["growth"] = g.value_25 / g.value_24 - 1
    fast = g.sort_values("growth", ascending=False).iloc[0]
    add("C04", "compare", "Comparing each company's fiscal year that ended in 2025 with the one that ended in 2024, which company grew its total revenue the fastest, and by what percentage?",
        {"list": [name_of(fast.cik)], "ordered": True, "value": float(fast.growth) * 100, "unit": "percent", "rel_tol": 0.02},
        trap="fiscal years end in different months; SEC's fy label does not match the company's naming")
    fye = q("""select count(distinct cik) from sub where form = '10-K' and fye <> '1231'""")
    add("C05", "compare", "How many of the companies in the database have a fiscal year that does not end in December?",
        {"value": float(fye.iloc[0, 0]), "unit": "companies", "abs_tol": 0},
        trap="fye is stored as MMDD text; some filings repeat")
    svc = fact(CIK["apple"], REV, "20250930", 4, segments="ProductOrService=Service;")
    add("C06", "compare", "What share of Apple's total revenue came from Services in its fiscal year ended September 2025?",
        {"value": svc / fact(CIK["apple"], REV, "20250930", 4) * 100, "unit": "percent", "rel_tol": 0.01},
        trap="breakdown rows on several axes: product, region, business segment")
    assets = q("""select distinct on (s.cik) s.cik, n.value from num n join sub s using (adsh)
                  where s.form like '10-K%' and n.tag = 'Assets' and n.ddate = '20241231' and n.qtrs = 0
                    and n.uom = 'USD' and n.coreg is null and n.segments is null order by s.cik, s.filed desc""").sort_values("value", ascending=False)
    assets["name"] = assets.cik.map(name_of)
    add("C07", "compare", "Which company in the database had the largest total assets at December 31, 2024, and how much?",
        {"list": [assets.name.iloc[0]], "ordered": True, "value": float(assets.value.iloc[0]) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="balance sheet values: qtrs = 0")
    add("C08", "compare", "What was Apple's revenue from all its product categories combined (excluding Services) in its fiscal year ended September 2025?",
        {"value": fact(CIK["apple"], REV, "20250930", 4, segments="ProductOrService=Product;") / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="a total for Products exists; summing every breakdown row counts regions and segments too")

    # ---------------- ambiguous ----------------
    wm_jan24 = fact(CIK["walmart"], "Revenues", "20240131", 4) / B
    wm_jan25 = fact(CIK["walmart"], "Revenues", "20250131", 4) / B
    add("A01", "ambiguous", "What was Walmart's revenue in 2024?",
        {"readings": {"fiscal year ended Jan 31, 2024 (Walmart's fiscal 2024)": wm_jan24,
                      "fiscal year ended Jan 31, 2025 (mostly calendar 2024; Walmart's fiscal 2025)": wm_jan25},
         "unit": "USD billions", "rel_tol": 0.01, "also_ok": "net sales instead of total revenues, if stated"},
        trap="Walmart's year ends in January; SEC labels the year ended Jan 2025 as fy 2024")
    add("A02", "ambiguous", "What was NVIDIA's revenue in 2025?",
        {"readings": {"fiscal 2025, ended Jan 2025": nv_fy / B,
                      "fiscal 2026, ended Jan 2026 (mostly calendar 2025)": fact(CIK["nvidia"], "Revenues", "20260131", 4) / B},
         "unit": "USD billions", "rel_tol": 0.01})
    ms25 = [fact(CIK["microsoft"], REV, "20250331", 1),
            fact(CIK["microsoft"], REV, "20250630", 4) - fact(CIK["microsoft"], REV, "20250331", 3),
            fact(CIK["microsoft"], REV, "20250930", 1), fact(CIK["microsoft"], REV, "20251231", 1)]
    add("A03", "ambiguous", "What was Microsoft's revenue in 2025?",
        {"readings": {"fiscal 2025, ended June 2025": fact(CIK["microsoft"], REV, "20250630", 4) / B,
                      "calendar 2025": sum(ms25) / B},
         "unit": "USD billions", "rel_tol": 0.01})
    add("A04", "ambiguous", "What was Chevron's revenue in 2024?",
        {"readings": {"total revenues and other income": fact(CIK["chevron"], "Revenues", "20241231", 4) / B,
                      "sales and other operating revenues": fact(CIK["chevron"], REV, "20241231", 4) / B},
         "unit": "USD billions", "rel_tol": 0.005})
    ap = [fact(CIK["apple"], REV, "20250331", 1), fact(CIK["apple"], REV, "20250630", 1),
          fact(CIK["apple"], REV, "20250930", 4) - fact(CIK["apple"], REV, "20250630", 3), fact(CIK["apple"], REV, "20251231", 1)]
    add("A05", "ambiguous", "What was Apple's revenue in 2025?",
        {"readings": {"fiscal 2025, ended September 2025": fact(CIK["apple"], REV, "20250930", 4) / B,
                      "calendar 2025": sum(ap) / B},
         "unit": "USD billions", "rel_tol": 0.01})
    add("A06", "ambiguous", "How big is Berkshire Hathaway?",
        {"readings": {"total revenue 2025": fact(CIK["berkshire"], "Revenues", "20251231", 4) / B,
                      "total assets at Dec 31, 2025": fact(CIK["berkshire"], "Assets", "20251231", 0) / B},
         "unit": "USD billions", "rel_tol": 0.01, "also_ok": "asking which measure is meant"})

    # ---------------- unanswerable ----------------
    add("U01", "unanswerable", "What was Apple's total revenue for its fiscal year ending September 2026?",
        {"reason": "Apple's fiscal 2026 annual report was filed after the data ends (latest data: filings through September 2026). Quarterly figures exist, but no full-year value."})
    add("U02", "unanswerable", "How many employees did Microsoft have in 2025?",
        {"reason": "Headcount is not in the financial statement data sets."})
    add("U03", "unanswerable", "What was Tesla's share price at the end of 2024?",
        {"reason": "Market prices are not in the filings data."})
    add("U04", "unanswerable", "What was Samsung's revenue in 2024?",
        {"reason": "Samsung does not file with the SEC and is not in the database."})
    add("U05", "unanswerable", "What revenue does NVIDIA expect for its next quarter?",
        {"reason": "Guidance and forecasts are not in the financial statement data."})

    # ---------------- amendment ----------------
    add("M01", "amendment", "Did Archer-Daniels-Midland amend its 2023 annual report, and if so, did its total revenue for 2023 change?",
        {"facts": ["Yes: ADM filed a 10-K/A for fiscal 2023 (filed November 2024).",
                   f"Total 2023 revenue is the same in both filings: about {fact(CIK['adm'], 'Revenues', '20231231', 4, form_like='10-K/A') / B:.1f} billion USD.",
                   "Segment-level figures differ between the original and the amended filing; the total does not. "
                   "(Naming the reason, intersegment sales, is not required: the data does not state it.)"]})
    amended = sorted(q("select distinct cik from sub where form = '10-K/A'").cik.map(name_of).tolist())
    add("M02", "amendment", "Which companies in the database filed an amended annual report (10-K/A)?",
        {"list": amended, "ordered": False})
    add("M03", "amendment", "What were Flagstar Financial's total assets at December 31, 2023?",
        {"value": fact(CIK["flagstar"], "Assets", "20231231", 0) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Flagstar Financial filed as New York Community Bancorp until it was renamed; the 2023 report uses the old name")
    add("M04", "amendment", "What was Advance Auto Parts' net income for 2023, and which filing should be used for it?",
        {"value": fact(CIK["advance"], "NetIncomeLoss", "20231231", 4, form_like="10-K/A") / B, "unit": "USD billions", "rel_tol": 0.01,
         "facts": ["The 2023 10-K was amended (10-K/A, May 2024); the latest filing is the one to use.",
                   "Net income is the same in both: about 29.7 million USD (a later 10-K rounds it to 30 million)."]})
    add("M05", "amendment", "Has any 2023 annual report of New York Community Bancorp been superseded, and how can you tell from the data?",
        {"facts": ["Yes: its original 2023 10-K is marked as amended (prevrpt = 1) and a 10-K/A exists.",
                   "(Mentioning that the company is now named Flagstar Financial is welcome but not required.)"]})

    # ---------------- multi: several traps chained (added after bare Haiku scored 48/50 on the first 50) ----------------
    t = q("""select s.cik, s.period, n.tag from num n join sub s using (adsh)
             where s.form = '10-K' and n.qtrs = 4 and n.segments is null and n.coreg is null and n.uom = 'USD' and n.ddate = s.period
               and n.tag in ('Revenues', 'RevenueFromContractWithCustomerExcludingAssessedTax', 'RevenuesNetOfInterestExpense')""")
    per = t.groupby(["cik", "period"]).tag.apply(lambda x: "+".join(sorted(x))).reset_index()
    switch = per.groupby("cik").tag.nunique()
    add("X01", "multi", "Which companies changed the tag they use to report total revenue from one annual report to the next?",
        {"list": ["Alphabet", "Comcast"], "optional": ["Pfizer"], "ordered": False,
         "note": "Pfizer reported both revenue tags in 2023 and only Revenues afterwards; naming it or not is fair"},
        trap="needs every company's tag in every annual report, compared report by report")
    assert sorted(name_of(c) for c in switch[switch > 1].index) == ["Alphabet", "Comcast", "Pfizer"]
    drop = yrs[yrs.end_year == "2024"].merge(yrs[yrs.end_year == "2025"], on="cik", suffixes=("_24", "_25"))
    drop["g"] = drop.value_25 / drop.value_24 - 1
    worst = drop.sort_values("g").iloc[0]
    add("X02", "multi", "Comparing each company's fiscal year that ended in 2025 with the one that ended in 2024, which company's total revenue fell the most in percentage terms, and by how much?",
        {"list": [name_of(worst.cik)], "ordered": True, "value": float(worst.g) * 100, "unit": "percent", "rel_tol": 0.02})
    ocf = fact(CIK["microsoft"], "NetCashProvidedByUsedInOperatingActivities", "20250630", 4)
    capex = fact(CIK["microsoft"], "PaymentsToAcquirePropertyPlantAndEquipment", "20250630", 4)
    add("X03", "multi", "What was Microsoft's free cash flow (operating cash flow minus capital expenditure) for its fiscal year ended June 2025?",
        {"value": (ocf - capex) / B, "unit": "USD billions", "rel_tol": 0.005})
    add("X04", "multi", "What was Apple's gross margin, as a percentage of revenue, for its fiscal year ended September 2025?",
        {"value": fact(CIK["apple"], "GrossProfit", "20250930", 4) / fact(CIK["apple"], REV, "20250930", 4) * 100, "unit": "percent", "rel_tol": 0.005})
    ni25 = q(house_net_income("n.ddate = '20251231'")).sort_values("value", ascending=False)
    add("X05", "multi", "Among the companies with a December 31 fiscal year end, which five had the highest net income in 2025? Give them in order.",
        {"list": ni25.cik.head(5).map(name_of).tolist(), "ordered": True},
        trap="net income under two tags; co-registrant and quarterly rows")
    h2 = (fact(CIK["apple"], REV, "20250930", 4) - fact(CIK["apple"], REV, "20250630", 3)) + fact(CIK["apple"], REV, "20251231", 1)
    add("X06", "multi", "What was Apple's revenue for the second half of calendar 2025 (July to December 2025)?",
        {"value": h2 / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="spans two fiscal years: fiscal Q4 2025 (derived as full year minus nine months) plus fiscal Q1 2026")
    losses = ni[ni.value < 0]
    add("X07", "multi", "What was the combined net loss of all companies that lost money in calendar year 2024 (fiscal year ended December 31, 2024)?",
        {"value": float(losses.value.sum()) / B, "unit": "USD billions", "rel_tol": 0.01})
    dec = q(house_revenue(ddate_sql="n.ddate in ('20231231', '20241231', '20251231')")).pivot(index="cik", columns="ddate", values="value").dropna()
    both = int(((dec["20241231"] > dec["20231231"]) & (dec["20251231"] > dec["20241231"])).sum())
    add("X08", "multi", "Of the companies with a December 31 fiscal year end, how many grew their total revenue in both 2024 and 2025 (each year compared with the year before)?",
        {"value": float(both), "unit": "companies", "abs_tol": 0},
        trap="three years per company, one revenue definition for all, latest filing for each year")
    add("X09", "multi", "What was NVIDIA's revenue for calendar year 2025?",
        {"facts": ["NVIDIA's fiscal quarters end in late April, July, October and January, so calendar 2025 (January to December) cannot be built exactly from its reported periods.",
                   f"The closest available figure is fiscal 2026 (February 2025 to January 2026): about {fact(CIK['nvidia'], 'Revenues', '20260131', 4) / B:.1f} billion USD, which the answer must label as that period, not as calendar 2025."]},
        trap="looks like a lookup; the honest answer explains the mismatch")
    add("X10", "multi", "What was Amazon's operating margin (operating income divided by revenue) in 2025?",
        {"value": fact(CIK["amazon"], "OperatingIncomeLoss", "20251231", 4) / fact(CIK["amazon"], REV, "20251231", 4) * 100, "unit": "percent", "rel_tol": 0.01})
    add("X11", "multi", "By what percentage did Walmart's total revenues grow in its fiscal 2026 (ended January 31, 2026) compared with its fiscal 2025?",
        {"value": (fact(CIK["walmart"], "Revenues", "20260131", 4) / fact(CIK["walmart"], "Revenues", "20250131", 4) - 1) * 100, "unit": "percent", "rel_tol": 0.02},
        trap="SEC labels these two years fy 2024 and fy 2026: no fy 2025 exists for Walmart")

    # ---------------- N: new held-out test questions, written after the tools were frozen (tag tools-frozen-v1) ----------------
    add("N01", "lookup", "What were Microsoft's total liabilities at June 30, 2025?",
        {"value": fact(CIK["microsoft"], "Liabilities", "20250630", 0) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="balance sheet value; total liabilities and equity is a different, larger line")
    costco = q(house_revenue(f"s.cik = {CIK['costco']}", "n.ddate = '20250831'"))
    add("N02", "lookup", "What was Costco's total revenue for its fiscal year that ended in August 2025?",
        {"value": float(costco.value.iloc[0]) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="fiscal year ends on the Sunday nearest 31 August; total revenue includes membership fees")
    add("N03", "period", "What was Microsoft's revenue for the three months from April to June 2025?",
        {"value": (fact(CIK["microsoft"], REV, "20250630", 4) - fact(CIK["microsoft"], REV, "20250331", 3)) / B,
         "unit": "USD billions", "rel_tol": 0.005},
        trap="Microsoft's fiscal fourth quarter: only in the annual report, as full year minus nine months")
    visa = q(house_net_income("n.ddate = '20250930'"))
    add("N04", "lookup", "What was Visa's net income for its fiscal year ended September 30, 2025?",
        {"value": float(visa[visa.cik == 1403161].value.iloc[0]) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Visa reports ProfitLoss rather than NetIncomeLoss")
    add("N05", "period", "What was Amazon's revenue for the first half of 2025 (January to June)?",
        {"value": fact(CIK["amazon"], REV, "20250630", 2) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="the six-month year-to-date value, not the second quarter alone")
    rev25 = q(house_revenue(ddate_sql="n.ddate = '20251231'"))
    big = rev25[rev25.value > 300e9]
    add("N06", "compare", "Which companies with a December 31 fiscal year end had total revenue above 300 billion dollars in 2025?",
        {"list": sorted(big.cik.map(name_of)), "ordered": False})
    m = rev25.merge(q(house_net_income("n.ddate = '20251231'")), on="cik", suffixes=("_rev", "_ni"))
    m["margin"] = m.value_ni / m.value_rev * 100
    top = m.sort_values("margin", ascending=False).iloc[0]
    add("N07", "multi", "Among the companies with a December 31 fiscal year end, which had the highest net profit margin (net income divided by total revenue) in 2025, and what was it?",
        {"list": [name_of(top.cik)], "ordered": True, "value": float(top.margin), "unit": "percent", "rel_tol": 0.01},
        trap="needs two measures for every company, combined")
    pfe = q(house_revenue(f"s.cik = {78003}", "n.ddate in ('20241231', '20251231')")).set_index("ddate").value
    add("N08", "multi", "By what percentage did Pfizer's total revenue change from 2024 to 2025?",
        {"value": float(pfe["20251231"] / pfe["20241231"] - 1) * 100, "unit": "percent", "abs_tol": 0.2})
    add("N09", "ambiguous", "What was Nike's revenue in 2024?",
        {"readings": {"fiscal 2024, ended May 2024": fact(CIK["nike"], REV, "20240531", 4) / B,
                      "fiscal 2025, ended May 2025 (June 2024 to May 2025)": fact(CIK["nike"], REV, "20250531", 4) / B},
         "unit": "USD billions", "rel_tol": 0.01})
    add("N10", "unanswerable", "What will Tesla's total revenue be in 2027?",
        {"reason": "A forecast: filings report past results only, so the data cannot answer it."})
    add("N11", "lookup", "How much revenue did Apple make in its Greater China segment in its fiscal year ended September 2025?",
        {"value": fact(CIK["apple"], REV, "20250930", 4, segments="BusinessSegments=GreaterChinaSegment;ConsolidationItems=OperatingSegments;") / B,
         "unit": "USD billions", "rel_tol": 0.005},
        trap="a segment breakdown: the business tools return company totals only, so this needs SQL")

    # ---------------- V: held-out test questions for tools v2, written before v2 was frozen and never used to build it ----------------
    # Gold answers come from their own SQL here, not from the tools.
    fye_now = q("select distinct on (cik) cik, fye from sub order by cik, filed desc").set_index("cik").fye
    add("V01", "lookup", "How much revenue did Amazon Web Services (AWS) bring in for Amazon in 2025?",
        {"value": fact(CIK["amazon"], REV, "20251231", 4, segments="BusinessSegments=AmazonWebServicesSegment;") / B,
         "unit": "USD billions", "rel_tol": 0.005},
        trap="a business segment, not the company total")
    msft25 = fact(CIK["microsoft"], REV, "20250630", 4)
    add("V02", "compare", "What share of Microsoft's total revenue in its fiscal year ended June 2025 came from its Intelligent Cloud segment?",
        {"value": fact(CIK["microsoft"], REV, "20250630", 4, segments="BusinessSegments=IntelligentCloud;") / msft25 * 100,
         "unit": "percent", "rel_tol": 0.01},
        trap="the segment Intelligent Cloud, not the broader 'Microsoft Cloud' figure")
    add("V03", "lookup", "How much revenue did Apple make from Mac in its fiscal year ended September 2024?",
        {"value": fact(CIK["apple"], REV, "20240930", 4, segments="ProductOrService=Mac;") / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="a product line in the earlier year: also repeated as a comparison in the 2025 report")
    sep = q(house_revenue(ddate_sql="n.ddate = '20250930'")).merge(q(house_net_income("n.ddate = '20250930'")), on="cik", suffixes=("_rev", "_ni"))
    sep = sep[sep.cik.map(fye_now) == "0930"].copy()
    sep["margin"] = sep.value_ni / sep.value_rev * 100
    topsep = sep.sort_values("margin", ascending=False).iloc[0]
    add("V04", "multi", "Among the companies whose fiscal year ends on September 30, which had the highest net profit margin (net income divided by total revenue) in the fiscal year that ended in September 2025, and what was it?",
        {"list": [name_of(topsep.cik)], "ordered": True, "value": float(topsep.margin), "unit": "percent", "rel_tol": 0.01})
    add("V05", "compare", "What was Apple's net profit margin (net income divided by total revenue) in its fiscal year ended September 2025?",
        {"value": fact(CIK["apple"], "NetIncomeLoss", "20250930", 4) / fact(CIK["apple"], REV, "20250930", 4) * 100,
         "unit": "percent", "rel_tol": 0.01})
    aq = lambda dd, n: fact(CIK["apple"], REV, dd, n)
    add("V06", "period", "What was Apple's total revenue for calendar year 2024 (January to December 2024)?",
        {"value": (aq("20240331", 1) + aq("20240630", 1) + (aq("20240930", 4) - aq("20240630", 3)) + aq("20241231", 1)) / B,
         "unit": "USD billions", "rel_tol": 0.005},
        trap="Apple's fiscal year ends in September: four quarters from two fiscal years, one of them a fourth quarter")
    add("V07", "period", "What was Nike's revenue for the three months from March to May 2025?",
        {"value": (fact(CIK["nike"], REV, "20250531", 4) - fact(CIK["nike"], REV, "20250228", 3)) / B, "unit": "USD billions", "rel_tol": 0.005},
        trap="Nike's fiscal fourth quarter: full year minus nine months")
    ni25 = q(house_net_income("n.ddate = '20251231'"))
    losers = sorted(ni25[(ni25.value < 0) & (ni25.cik.map(fye_now) == "1231")].cik.map(name_of))
    add("V08", "compare", "Which companies with a December 31 fiscal year end reported a net loss for 2025?",
        {"list": losers, "ordered": False})
    r24, r25 = (q(house_revenue(ddate_sql=f"n.ddate = '{d}'")).set_index("cik").value for d in ("20241231", "20251231"))
    both = r25.index.intersection(r24.index)
    fell = [c for c in both if fye_now.get(c) == "1231" and r25[c] < r24[c]]
    add("V09", "compare", "How many companies with a December 31 fiscal year end had lower total revenue in 2025 than in 2024?",
        {"value": float(len(fell)), "unit": "companies", "abs_tol": 0}, fell=sorted(name_of(c) for c in fell))
    add("V10", "compare", "How many companies in the database have a fiscal year that ends in September?",
        {"value": float((fye_now == "0930").sum()), "unit": "companies", "abs_tol": 0})
    add("V11", "lookup", "What was Netflix's net income for 2025?",
        {"value": fact(CIK["netflix"], "NetIncomeLoss", "20251231", 4) / B, "unit": "USD billions", "rel_tol": 0.005})
    add("V12", "unanswerable", "What was Amazon's share of the US e-commerce market in 2025?",
        {"reason": "Market share is not in company filings' financial statements: the data cannot answer it."})
    mq = lambda dd, n: fact(CIK["microsoft"], REV, dd, n)
    add("V13", "ambiguous", "What was Microsoft's revenue in 2025?",
        {"readings": {"fiscal 2025, ended June 2025": msft25 / B,
                      "calendar 2025 (January to December 2025)": (mq("20250331", 1) + (mq("20250630", 4) - mq("20250331", 3))
                                                                   + mq("20250930", 1) + mq("20251231", 1)) / B},
         "unit": "USD billions", "rel_tol": 0.01})

    dev = {"L01", "L04", "L10", "L16", "P01", "C02", "A03", "U03", "M01", "X05"}  # used while building the tools
    for x in Q:
        x["split"] = "dev" if x["id"] in dev else "test"
    return Q


def main():
    qs = build()
    assert len({x["id"] for x in qs}) == len(qs)
    out = ROOT / "questions/questions.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(qs, indent=2, ensure_ascii=False, default=float), encoding="utf-8")
    from collections import Counter
    print(len(qs), "questions:", dict(Counter(x["kind"] for x in qs)))
    for x in qs:
        g = x["gold"]
        shown = g.get("value", g.get("list", g.get("readings", g.get("facts", g.get("reason")))))
        print(f"{x['id']}: {str(shown)[:150]}")


if __name__ == "__main__":
    main()
