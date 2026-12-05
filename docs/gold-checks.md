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
