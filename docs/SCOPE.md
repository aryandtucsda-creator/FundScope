# FundScope

**A self-updating report card for Indian mutual funds, plus a behavioural-risk lab that tells investors whether today's market move is normal before they panic-sell or chase a rally.**

## Problem
Most Indian investors can't tell whether an active fund is worth its fees, and many lose money by selling during falls and buying after rallies.

## Data
- Full NAV history of every scheme (historical-mf-data archive + mfapi.in)
- AMFI scheme master, expense ratios and category flows
- Gold, gilt, sector and international funds as stand-ins for other assets
- Free commodity prices; historical news (GDELT)

## Layer 1 — FundScope Analytics (data analytics)
- **Active vs passive:** share of active funds beating a same-category index fund over rolling 1-, 3-, 5- and 10-year windows
- **Cost of regular plans:** ₹ lost on a ₹10,000 monthly SIP versus the direct plan
- **Survivorship-bias corrected:** closed and merged funds included
- **Skill vs luck:** bootstrap tests with false-discovery-rate correction
- **Risk-adjusted returns:** alpha, beta, Sharpe, Sortino, maximum drawdown
- **Persistence:** quartile transition matrices (Markov chain)
- **Expense ratio vs returns**
- **Behaviour gap:** fund returns vs what investors actually earned (silver, small-cap and thematic case studies)
- **SIP simulator** with XIRR
- **Warehouse:** star schema with SCD Type 2 for SEBI's 2017 recategorisation
- **Validation:** headline numbers cross-checked against S&P SPIVA India

## Layer 2 — FundScope Risk Lab (ML)
- **Panic Check:** is this fall normal? Past episodes, recovery base rates, market-wide vs fund-specific (factor-model residuals), similar past moments (k-NN analogs), news match
- **FOMO Check:** is this rally crowd-chasing? Outcomes of buying after similar rallies, lump sum vs SIP, momentum vs mean reversion per fund
- **Exceptions layer:** register of unusual events (2008, 2013, 2016, 2018 IL&FS, March 2020 COVID crash, April 2020 Franklin Templeton, 2022 rate hikes); statistics with and without them; "no reliable history" warning (out-of-distribution detection)
- **Fund DNA:** sector and asset exposures (returns-based style analysis, ridge/lasso)
- **Domino map:** cross-sector spillovers (Granger causality, Diebold–Yilmaz) checked against input-output links
- **Market mood detector:** hidden Markov model
- **News sentiment** (FinBERT) and event studies on panic selling
- **Risk-appetite matcher:** risk profile → historically fitting funds and mixes, Monte Carlo outcome ranges, efficient frontier
- **Scenario stress tests**
- Shows history and uncertainty, never buy/sell calls. Free and informational.

## Stack
Python · DuckDB · dbt (dbt-duckdb) · pandas · statsmodels · scikit-learn · hmmlearn · Hugging Face Transformers (FinBERT) · static HTML dashboard on GitHub Pages · GitHub Actions nightly refresh · Power BI

## Estimated effort
Analytics ~55–60 h · Risk Lab ~53–58 h

*Analysis, not investment advice.*
