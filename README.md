# SEC Filings Agent

An AI agent that answers questions about US public companies' financial statements, built on the SEC's Financial Statement Data Sets.

The project measures what an agent needs before it can be trusted with real financial data: a semantic layer (NVIDIA Auto Ontology, as generated and after human certification), checks and guardrails around the model, and the model itself (Claude Haiku against Kimi, an open model). Every answer is scored against figures from the companies' published 10-K and 10-Q reports.

Work in progress.
