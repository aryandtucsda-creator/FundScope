# FundScope — Project Brief

*Claude reads this first at the start of every session. Change it only when a decision changes.*

> **Agreed scope (17 Dec 2026): see `docs/SCOPE.md`.** Where they differ, SCOPE.md wins.

## One line
A self-updating report card for Indian mutual funds that answers two questions: do actively managed funds beat cheap index funds, and how much does the regular plan cost investors compared with the direct plan of the same fund?

## Who it's for
- Recruiters for data-analyst internships at fintech and product startups
- LinkedIn readers (one headline finding per release)

## Core questions
1. **Active vs passive:** what share of active funds beat an index fund of the same category over rolling 1-, 3-, 5- and 10-year windows?
2. **Cost of the regular plan:** for the same fund, how much less does a ₹10,000 monthly SIP end up with in the regular plan than in the direct plan? (Direct plans exist from January 2013.)
3. **Persistence:** do top-quartile funds stay top-quartile in the next period?
4. **Expense ratio vs returns:** does paying a higher expense ratio buy better returns?

## Data sources
| Source | What it gives | Where it can run |
|---|---|---|
| github.com/captn3m0/historical-mf-data | Full NAV history of all schemes | Laptop, Claude's shell, GitHub Actions |
| mfapi.in | Daily NAV updates per scheme | Laptop, GitHub Actions |
| AMFI NAVAll.txt | Scheme master: AMC, category, plan, option | Laptop, GitHub Actions |
| AMFI TER data | Expense ratios | Laptop, GitHub Actions |

Claude's shell reaches GitHub and PyPI but not AMFI or mfapi.in, so scripts that call those run in the VS Code terminal or in GitHub Actions. Exact file formats get verified in M1.

## Stack
- **Python 3.13** in a venv (`.venv`), installed with `pip install -e ".[dev,dbt]"`
- **DuckDB** — the warehouse: one file, full SQL, fast on crores of rows
- **dbt-core + dbt-duckdb** — the pipeline as layered SQL models (staging → intermediate → marts) with built-in data tests
- **pandas** — analysis notebooks
- **Static HTML dashboard** — light theme, serif fonts, green heatmaps; hosted free on GitHub Pages
- **GitHub Actions** — nightly refresh and redeploy (the "updates itself" hook)
- **Power BI** version of the dashboard — Stage 4 extra

## Repo layout
```
FundScope/
├── docs/                 BRIEF, STATUS, DECISIONS, LEARN
├── ingest/               Python scripts that download raw data
├── data/                 raw files + warehouse (git-ignored)
├── transform/            dbt project (staging, intermediate, marts)
├── analysis/             notebooks for findings and charts
├── site/                 dashboard source (deployed to GitHub Pages)
└── .github/workflows/    nightly pipeline
```

## Milestones
> Superseded by the build parts P1–P13 in BLUEPRINT.md §9.
**Stage 3 — implementation**

| # | Milestone | Done when | Hours |
|---|---|---|---|
| M1 | Setup + ingest | conda env works; raw NAVs, scheme master and TER land in `data/raw`; row counts logged; repo published on GitHub | 4–5 |
| M2 | Clean + model | dbt staging and dimension tables; direct and regular twins matched; every active fund mapped to an index-fund benchmark; dbt tests pass | 5–6 |
| M3 | Analysis marts | rolling returns, % of active funds beating benchmark, regular-plan cost in ₹, persistence tables | 5–6 |
| M4 | Dashboard | fund search "report card", category leaderboards, heatmaps; runs from exported JSON | 5–6 |
| M5 | Automation | nightly GitHub Action rebuilds the data and redeploys the site | 2 |

**Stage 4 — evaluation + features (6–8 h):** cross-check headline numbers against the S&P SPIVA India scorecard, data-quality report, Power BI version, extra features.

**Stage 5 — showcase (about 5 h):** demo video, PPT, final README, LinkedIn post.

## Rules
- Analysis, not investment advice. The site and README say so.
- No scraping of any site whose terms forbid it.
- Raw data never goes into git.

## How we work (token-saving workflow)
1. **One chat per milestone.** Open a new chat and say "Continue FundScope — M2". Claude reads BRIEF.md and STATUS.md instead of you re-explaining. Long chats cost more because every new message carries the whole history.
2. **Claude writes files straight into this folder.** No code pasted into chat, no files re-sent. You open them in VS Code.
3. **Heavy runs happen outside the chat.** Downloads and full pipeline runs go in your VS Code terminal or GitHub Actions. Claude reads only summaries (row counts, the last lines of an error), never raw data.
4. **Errors:** paste only the last ~20 lines of a traceback.
5. **Milestone-sized asks** ("do M3") rather than many small ones.
6. **You run git** — commit and push from VS Code under aryandtucsda-creator. Claude never pushes.
7. **End of every session:** Claude updates STATUS.md (done / next / blockers), adds any new decision to DECISIONS.md and any new concept to LEARN.md.
