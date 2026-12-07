# How the gold answers were checked

Every gold answer is computed by a query in `src/questions.py` against the same Postgres database the agent uses. The values come from the companies' own XBRL filings, which are the machine-readable copy of the published 10-K and 10-Q reports.

As a second check, the values below were compared with the figures the companies reported publicly. All of them match to the stated precision.

| Question | Company and figure | Gold | Reported |
|---|---|---|---|
| L01 | Apple revenue, fiscal 2025 | 416.161 B | 416.2 B |
| L02 | Microsoft net income, fiscal 2025 | 101.832 B | 101.8 B |
| L03 | NVIDIA revenue, fiscal 2025 | 130.497 B | 130.5 B |
| L04 | Amazon cash and equivalents, 31 Dec 2024 | 78.779 B | 78.8 B |
| L05 | Tesla diluted EPS, 2024 | 2.04 | 2.04 |
| L06 | Walmart total revenues, fiscal 2025 | 680.985 B | 681.0 B |
| L07 | Apple iPhone revenue, fiscal 2025 | 209.586 B | 209.6 B |
| L09 | JPMorgan net revenue, 2024 | 177.556 B | 177.6 B |
| L10 | Berkshire total assets, 31 Dec 2024 | 1,153.881 B | 1,153.9 B |
| L15 | Apple revenue, fiscal 2022 | 394.328 B | 394.3 B |
| L16 | Intel net loss, 2024 | -18.756 B | -18.8 B |
| P01 | NVIDIA Q4 fiscal 2025 revenue | 39.331 B | 39.3 B |
| P02 | Microsoft calendar 2024 revenue (4 quarters) | 261.802 B | 61.9 + 64.7 + 65.6 + 69.6 |
| P03 | Apple December 2024 quarter revenue | 124.300 B | 124.3 B |
| P04 | Amazon Q2 2025 revenue | 167.702 B | 167.7 B |
| P05 | Tesla Q4 2024 revenue | 25.707 B | 25.7 B |
| P08 | Walmart quarter ended 31 Oct 2025 | 179.496 B | 179.5 B |
| C03 | Mastercard net margin 2024 | 45.7 % | 12.9 B / 28.2 B |
| C07 | JPMorgan total assets, 31 Dec 2024 | 4,002.814 B | 4,002.8 B |

## Definitions the gold answers depend on

Some questions need a definition the raw data does not give. The gold answers use these, and the certified ontology will state them:

- **Total revenue**: `Revenues` if the company reports it; otherwise `RevenueFromContractWithCustomerExcludingAssessedTax`; for banks, `RevenuesNetOfInterestExpense`.
- **Net income**: `NetIncomeLoss`; otherwise `ProfitLoss` (Mastercard, Visa, Caterpillar, Broadcom and Estee Lauder report it that way).
- **One value per fact**: consolidated (`coreg` is NULL), no breakdown (`segments` is NULL), and taken from the latest filing that reports it, because each value repeats as a prior-year comparison in later filings.
- **Fourth quarter**: annual reports carry no Q4 figure, so Q4 = full year (`qtrs = 4`) minus the nine-month year to date (`qtrs = 3`).

## Data facts found while writing the questions

- SEC's `fy` label does not always match the company's own fiscal-year name. NVIDIA's year ended January 2025 is labelled `fy = 2024`; Advance Auto Parts' calendar 2025 report is labelled `fy = 2026`.
- Flagstar Financial appears under three names (New York Community Bancorp, Flagstar Financial, Flagstar Bank) with one CIK.
- ADM's 10-K/A for 2023 changed segment figures but not total revenue. The original 10-K is not flagged `prevrpt = 1`, although it was amended; New York Community Bancorp's is.

## New test questions (N01–N11)

Written after the business tools were frozen (git tag `tools-frozen-v1`), so they played no part in building them. Each gold value comes from an independent query in `src/questions.py`, not from the tools' code, and was compared with the figure the company reported.

| Question | Company and figure | Gold | Reported |
|---|---|---|---|
| N01 | Microsoft total liabilities, 30 June 2025 | 275.524 B | 275.5 B |
| N02 | Costco total revenue, fiscal 2025 | 275.235 B | 275.2 B |
| N03 | Microsoft revenue, April–June 2025 (fiscal Q4) | 76.441 B | 76.4 B |
| N04 | Visa net income, fiscal 2025 | 20.058 B | 20.1 B |
| N05 | Amazon revenue, first half 2025 | 323.369 B | 155.7 B + 167.7 B |
| N06 | Revenue above 300 B in 2025 (December year end) | Alphabet 402.8, Amazon 716.9, Berkshire 371.4, Exxon 332.2, UnitedHealth 447.6 | same |
| N07 | Highest net margin 2025: Mastercard | 14.968 / 32.791 = 45.6 % | 15.0 B / 32.8 B |
| N08 | Pfizer revenue change 2024 → 2025 | 63.627 → 62.579 B, −1.65 % | 63.6 B → 62.6 B |
| N09 | Nike revenue, fiscal 2024 and fiscal 2025 | 51.362 B / 46.309 B | 51.4 B / 46.3 B |
| N11 | Apple Greater China revenue, fiscal 2025 | 64.377 B | 64.4 B |

N10 (Tesla's 2027 revenue) is a forecast: unanswerable from filings.

## Test questions for tools v2 (V01–V13)

Written while tools v2 was being built, after its tools had been checked against the existing questions, and never run against the tools before the v2 freeze. They test what v2 adds (breakdowns, margins, calendar periods, screens over many companies) plus a plain lookup, an unanswerable and an ambiguous question. Each gold value comes from its own query in `src/questions.py`, not from the tools.

| Question | Company and figure | Gold | Check |
|---|---|---|---|
| V01 | Amazon Web Services segment revenue, 2025 | 128.725 B | segment row of the 2025 10-K |
| V02 | Microsoft Intelligent Cloud share of revenue, fiscal 2025 | 106.265 / 281.724 = 37.72 % | segment and total rows of the same 10-K |
| V03 | Apple Mac revenue, fiscal 2024 | 29.984 B | reported 29.98 B |
| V04 | Highest net margin, September year end, fiscal 2025: Visa | 50.15 % | 20.058 B / 40.0 B |
| V05 | Apple net margin, fiscal 2025 | 26.92 % | 112.0 B / 416.2 B |
| V06 | Apple revenue, calendar 2024 | 90.753 + 85.777 + 94.930 + 124.300 = 395.76 B | quarters reported 90.8, 85.8, 94.9, 124.3 B |
| V07 | Nike revenue, March–May 2025 (fiscal Q4) | 46.309 − 35.212 = 11.097 B | reported 11.1 B |
| V08 | Net loss in 2025, December year end | Ford (−8.16 B, reports ProfitLoss), Intel (−0.27 B), Flagstar (−0.18 B) | Boeing's 2025 result is positive (2.24 B) |
| V09 | Lower revenue in 2025 than 2024, December year end | 10: Advance Auto Parts, ADM, Chevron, Comcast, Exxon Mobil, General Motors, Intel, Pfizer, Tesla, UPS | house revenue rows, both years |
| V10 | Companies with a September fiscal year end | 5: Apple, Qualcomm, Starbucks, Visa, Disney | latest fiscal year end per company |
| V11 | Netflix net income, 2025 | 10.981 B | 10-K row |
| V13 | Microsoft revenue "in 2025" | fiscal 2025: 281.724 B; calendar 2025: 305.453 B | four quarters, one a fiscal Q4 |

V12 (Amazon's US e-commerce market share) is not in the financial statements: unanswerable.
