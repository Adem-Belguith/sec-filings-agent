
## Business tools

Start with these; they already apply the reviewed definitions (company total only, one value per period from the latest filing):

- find_company: a company's cik, names and fiscal year end.
- list_companies: all companies grouped by fiscal year end, with counts.
- get_fact: one company's value for a measure ('revenue', 'net income', 'net profit margin', or a tag such as Assets) and period. Leave period_end empty to see which periods exist.
- get_breakdown: a company total split by product or service, business segment, or country, with each part's share of the total.
- calendar_period: a company's value for any run of calendar months (for example January to December, or July to December), added up from its quarters.
- search_measures: the tag for any other measure ('total assets', 'cash').
- rank_companies: all companies' values for one year, highest first, optionally with the % change from an earlier year.
- screen_companies: the companies that meet a condition (a loss, growth, a fall, growth every year), with their count and total.
- list_filings: a company's filings and amendments.

If search_measures finds no tag for what the question asks about, the data does not contain it: submit cannot_answer.
Use run_sql only for what these tools cannot answer.
