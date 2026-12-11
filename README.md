# SEC Filings Agent

An AI agent that answers questions about US public companies' financial statements, using the SEC's own data. The question behind it: **can a small open model running on one cheap GPU answer like a much stronger model if it gets the right tools?**

Short answer: the tools closed almost half the gap. With well-defined business tools, Qwen 3.5 4B went from 61% to 76% correct on the same questions, while Claude Haiku stayed at 96–97% with or without them. For Haiku, the tools changed cost and speed, not accuracy.

![Share of correct answers by question kind](docs/results.svg)

## What makes this data hard

The data is the SEC's [Financial Statement Data Sets](https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets): every number companies file in their 10-K and 10-Q reports, as tables. I loaded 11 quarters (2024 Q1 to 2026 Q3) for 56 companies: 700 filings and 350,000 reported values. The raw tables are full of traps that a plain SQL query falls into:

- **Fiscal years differ.** Apple's year ends in September, NVIDIA's in January. "2025" means different months for each company.
- **Quarter or year to date.** The same row layout holds three months, nine months or a full year. Only a column count tells them apart.
- **The same number appears many times.** Every report repeats last year's figures as comparisons, so a naive sum counts them twice.
- **Amended filings.** Some companies restated their results (10-K/A). The latest filing is the right one.
- **Several names for one idea.** Revenue is reported under at least three different tags depending on the company; banks report it net of interest expense.
- **Totals versus parts.** Segment and country breakdowns sit in the same table as the company total.

## The questions

85 questions, each with a gold answer taken from the database and cross-checked against the published reports ([docs/gold-checks.md](docs/gold-checks.md)). They cover seven kinds: simple lookups, periods (quarters, calendar years), comparisons across companies, multi-step questions, ambiguous wording, amended filings, and questions the data cannot answer.

- **10 dev questions** were used to build and debug the tools.
- **75 test questions** were only used to measure. 13 of them (V01–V13) were written after the second set of tools was frozen, so they are new to the tools as well as to the models.

Every condition answered every test question 3 times. Answers are scored by code (numbers within a tolerance, names matched) with a Claude Opus judge for wording checks ([src/score.py](src/score.py)).

## The agent and its tools

The agent talks to a tool server ([src/sec_server.py](src/sec_server.py)) over MCP. The baseline gives it SQL only: it sees the tables and must write the queries. The business tools instead answer in business terms: "NVIDIA's revenue for the quarter ending January 2025", "rank companies by net margin", "Apple's revenue by product". Behind each tool is a definition that handles the traps above once, correctly.

Those definitions come from a **semantic layer**, [NVIDIA Auto Ontology](https://github.com/NVIDIA/auto-ontology). It generated a draft description of the tables, which I then reviewed and certified against the SEC's documentation ([ontology/certification.json](ontology/certification.json)). Two findings from that step:

- The generated draft got a key column wrong: it read `qtrs = 0` as "annual", but in SEC data it means a point in time. Annual is 4. An agent trusting the draft would have mixed balance-sheet and income figures.
- Giving the agent the ontology to search did not help on its own. Its search matches term names only, so questions like "revenue" found nothing. The value showed up once the certified definitions were compiled into tools.

Two versions of the tools:

- **Tools v1:** company lookup, one value per measure and period, rankings, filing history.
- **Tools v2:** adds breakdowns (segment, product, country), calendar periods built from quarters, net margin, fourth quarters derived from the full year, and company screens. It was frozen (git tag `tools-frozen-v2`) after the dev check and before any test run.

## Results

| Condition | All 75 test questions | Same 62 as tools v1 | Always right | Never right | Median time |
|---|---|---|---|---|---|
| Qwen 3.5 4B + tools v1 | – | 61% | 28 | 17 | 40 s |
| Qwen 3.5 4B + tools v2 | 78% | 76% | 43 | 8 | 23 s |
| Haiku 5.5, SQL only | 96% | 96% | 70 | 1 | 12 s |
| Haiku 5.5 + tools v2 | 97% | 96% | 71 | 1 | 10 s |

"Always right" and "never right" count questions over their 3 runs. Full tables and intervals: [docs/results.md](docs/results.md).

**Better tools help a small model a lot.** Qwen gained 15 points on the same questions (bootstrap 95% interval +5 to +25). Comparisons across companies doubled from 46% to 92%, and Qwen learned to say when the data has no answer (67% to 94%). The gap to Haiku went from 35 points to 20.

**They did not fix reasoning.** Multi-step questions stayed Qwen's weak spot (39% to 46%, against Haiku's 92–95%). The tools make each step reliable; chaining the steps is still the model's job.

**For a strong model, tools are about cost.** Haiku's accuracy did not move (+0.4 points, interval −2.7 to +3.6). It used 3 tool calls instead of 5 and reported half the cost (US$0.33 against US$0.69 for its 225 runs, as reported by Claude Code). It still missed one question every time: M04, which asks which filing to use for a restated year.

**Without tools, the small model fails.** On a 22-question sample, Qwen with SQL only answered at most 1 correctly; most runs hit the 40-step limit.

## Reproduce

Python 3.13, Docker (NVIDIA Auto Ontology and its Postgres database run in Docker, from Auto Ontology's own compose files), and Ollama for Qwen.

```
python src/load_sec.py            # SEC quarter zips unpacked in data/raw/<quarter>/ -> data/sec.duckdb
python src/to_postgres.py         # load them into Postgres
python src/certify.py             # apply the certified definitions to Auto Ontology
python src/run_claude.py --harness T2 --reps 3     # Haiku via Claude Code (claude -p)
python src/run_open.py --harness T2 --reps 3       # Qwen via Ollama
python src/score.py && python src/report.py
```

The quarter files come from the SEC page linked above; SEC asks automated downloads to send a contact User-Agent. The Qwen runs were done on Google Colab's free T4 GPU ([colab/](colab/)), with the certified definitions exported to a file, because Auto Ontology does not run there.

## Notes

- Haiku ran through Claude Code in headless mode (`claude -p`), from an empty folder with only the SEC tools allowed, so it could not read the questions or the gold answers.
- An open model on NVIDIA's free API (Kimi) was dropped early: about 5 minutes per question, and 2 calls in 3 failed.
- Raw runs are kept out of git (`runs/`); `docs/results.md` holds the scored summary.
