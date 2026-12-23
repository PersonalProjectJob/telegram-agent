# Crawl policy

Values read by the crawler at start-up. Change them here, not in code. Source: SKILL v1.0 and Guideline v1.0.

| key | value | meaning |
|---|---|---|
| target_per_source | 20 | accepted offers wanted per source; a target, never a quota |
| max_per_brand | 3 | new offers per brand per batch, all sources together |
| min_days_left | 3 | reject a known expiry earlier than the US date plus this many days |
| near_expiry_days | 7 | flag offers ending within this many days |
| max_evidence_age_days | 14 | reject an offer whose source last checked or updated it longer ago |
| max_pages_per_source | 60 | page budget per source and run |
| target_openings | 20 | Grand Opening locations wanted per run |
| opening_lookback_days | 30 | also look for past openings whose promotion states a later end date |
| delay_seconds | 2 | minimum gap between requests to one host, plain HTTP |
| browser_delay_seconds | 6 | minimum gap between pages of one host in Firefox; each page loads many files, and DealNews answered HTTP 429 at 2 s |
