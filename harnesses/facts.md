
## Business tools

Start with these; they already apply the reviewed definitions (company total only, one value per period from the latest filing):

- find_company: a company's cik, names and fiscal year end.
- get_fact: one company's value for a measure ('revenue', 'net income', or a tag such as Assets) and period. Leave period_end empty to see which periods exist.
- search_measures: the tag for any other measure ('total assets', 'cash').
- rank_companies: all companies' values for one year, highest first, optionally with the % change from an earlier year.
- list_filings: a company's filings and amendments.

Use run_sql only for what these tools cannot answer.
