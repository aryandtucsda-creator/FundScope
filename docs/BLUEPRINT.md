# FundScope — Blueprint (Analytics layer)

*The technical plan for Layer 1. The Risk Lab gets its own blueprint later; hooks for it are marked* **[RL]**.
*Read with SCOPE.md (what) and BRIEF.md (how we work). This file is the "how it's built".*

---

## 1. What "done" looks like
- A live website (GitHub Pages) that refreshes itself every night
- Every Indian mutual fund searchable, each with a one-page report card
- Five headline findings, each backed by a reproducible SQL/Python pipeline:
  1. Share of active funds that beat a same-category index fund (survivorship-corrected)
  2. ₹ cost of regular plans versus direct plans
  3. How many "winning" funds are skill versus luck
  4. Whether winners keep winning
  5. The behaviour gap: what investors actually earned versus what their funds returned
- Numbers cross-checked against S&P SPIVA India
- A methodology page that explains every choice

---

## 2. Architecture

```mermaid
flowchart LR
  A[historical-mf-data<br/>funds.db SQLite] --> I[ingest/ Python]
  B[AMFI scheme master<br/>TER, flows, AUM] --> I
  I --> R[data/raw<br/>Parquet]
  R --> W[(DuckDB warehouse)]
  W --> S[dbt staging]
  S --> M[dbt marts]
  M --> N[analysis notebooks]
  M --> E[export JSON / Parquet]
  E --> P[site on GitHub Pages]
  G[GitHub Actions nightly] -.runs.-> I
```

**Flow in one sentence:** download raw files → store as Parquet → load into DuckDB → clean and model with dbt (staging → intermediate → marts) → analyse and export → static site.

---

## 3. Data sources (verified status)

| Source | Format | Status |
|---|---|---|
| github.com/captn3m0/historical-mf-data — release `funds.db.zst` | SQLite (zstd-compressed, ~383 MB download), tables `schemes`, `nav`, `securities`; daily releases; MIT licence | **Verified 17 Dec 2026** |
| Same repo, `data/` folder | Raw AMFI daily exports, unchanged: category headings, AMC lines, and (from Aug 2025) Plan/Option columns | **Verified 17 Dec 2026** — names and categories are last known, not point-in-time (DATA_PROFILE.md) |
| AMFI `NAVAll.txt` | Current scheme master | **Dropped** — the daily reports above hold the same fields plus closed schemes |
| github.com/captn3m0/india-mutual-fund-ter-tracker | AMFI's TER page, git-scraped hourly since Apr 2023; MIT | **Verified 17 Dec 2026** — per fund, not per scheme code |
| AMFI monthly category flows and scheme-wise AUM | Excel/HTML reports | Verify in P9 |
| mfapi.in | JSON NAV per scheme | Fallback / daily top-up |

Known data problems (from the archive's README): invalid ISINs (`NOTAPP`, `NA`, `IINF…`, lowercase) and invalid NAV strings (`#N/A`, `#DIV/0!`, `N.A.`, `B.C.`). Staging models must clean these.

**Disk:** keep roughly 6–8 GB free on C: for raw + warehouse files.

---

## 4. Repository layout

```
FundScope/
├── docs/                    BRIEF, SCOPE, BLUEPRINT, STATUS, DECISIONS, LEARN, INTERVIEW
├── src/fundscope/           Python package
│   ├── cli.py               one command line: fundscope ingest | build | export | all
│   ├── config.py            paths and settings (data folder can live anywhere)
│   ├── ingest/              nav_archive.py, amfi_daily.py, ter.py, flows.py
│   ├── metadata/            parse.py (plan/option from names), build.py (scheme_meta)
│   ├── metrics/             returns.py, xirr.py, findings.py, risk.py, stats.py
│   ├── analysis.py          notebook helpers: read-only warehouse, house style, figures
│   └── export/              site_data.py
├── transform/               dbt project
│   ├── models/staging/      stg_nav, stg_schemes, stg_securities, stg_ter, stg_flows
│   ├── seeds/               category_map.csv (AMFI label → canonical category)
│   ├── models/intermediate/ int_twin_pairs, int_benchmark_map, int_ter_matched
│   ├── models/marts/        core/ (dims, facts), returns/ (P6), findings/ (P7)
│   ├── models/audit/        row counts, review lists
│   ├── macros/              cleaning rules
│   └── tests/               custom data tests
├── analysis/                notebooks, one per finding; figures/ (PNG charts)
├── site/                    dashboard source
├── tests/                   pytest for Python code
├── data/                    git-ignored: raw/, interim/, warehouse/
├── .github/workflows/       nightly.yml
├── environment.yml          conda environment
└── pyproject.toml           package + tool settings
```

---

## 5. Data model (star schema)

**Dimensions** (keyed by natural keys: scheme_code, AMC name, category name — see DECISIONS, P4)
- `dim_date` — every calendar day, with trading-day flag (read from equity NAVs), first/last trading day of month, quarter, Indian financial year
- `dim_amc` — fund houses
- `dim_category` — SEBI categories (Large Cap, Flexi Cap, Gilt, …) with asset class
- `dim_scheme` — one row per scheme with its **last known** name, AMC and category (P3 found that AMFI's history is relabelled, so there are no true point-in-time categories to keep). Built from `data/interim/scheme_meta.parquet`. Columns: scheme_code, ISIN(s), scheme_name, fund_name, AMC, category, asset_class, vehicle (active/index/etf/fof), plan (direct/regular), option (growth/IDCW…), structure, first/last NAV date, status (active/closed/merged)

**Facts**
- `fact_nav_daily` — scheme_code, date, nav (grain: one row per scheme per trading day)
- `fact_ter_monthly` — expense ratio by **fund** and month (Regular and Direct side by side); P5 links funds to scheme codes
- `fact_flows_monthly` — category net flows; scheme AUM where available

**Bridges / maps**
- `int_twin_pairs` — each direct plan matched to its regular twin, one-to-one, chosen on NAV evidence (`int_twin_candidates`)
- `int_benchmark_map` — each active equity share class mapped to an index-fund benchmark (category index, sector index or Nifty 500), via `int_benchmark_funds` and the `index_catalog` / `benchmark_rules` seeds
- `int_ter_matched` — monthly TER per scheme code, through `int_ter_fund_links` (TER names chained across renames)
- `int_scheme_enriched` — category for findings (legacy funds inferred from names) and `closure_type`
- **[RL]** `int_proxy_assets` — gold, silver, gilt, sector and international funds tagged for the Risk Lab

**Returns layer (P6, schema `returns`)** — growth-like share classes only (option growth or unknown)
- `fact_return_daily` — screened daily log returns and a total-return index `adj_nav` (bad NAVs dropped, rebases and splits taken out, impossible equity moves zeroed)
- `dim_return_basis` — per class: total return or `payout_suspected` (unknown-option classes checked against a growth sibling), plus screening counts
- `fact_nav_monthly` — month-end price (last NAV ≤ month end, ≤ 7 days old) and SIP price (first NAV ≥ the 1st) per class and month
- `fact_sip_cashflows` → `mart_sip_returns` — trailing 1/3/5/10-year ₹10,000 SIPs; XIRR in a dbt Python model

**Findings layer (P7, schema `findings`)**
- `fact_active_vs_passive` → `mart_active_vs_passive` — Finding 1: each open-ended active equity fund (one class per fund and plan) vs its category's index fund, same plan, every rolling 1/3/5/10-year window; status survived / closed / gap; summary per plan × peer group × window, survivorship-corrected and survivors-only
- `dim_regular_cost_pair` → `fact_regular_cost_cashflows` → `mart_regular_cost` (dbt Python, XIRR) → `mart_regular_cost_by_category` — Finding 2: the same ₹10,000 SIP in both plans of each twin pair (3/5/10 years and the full run), with the whole-life exclusion check and the NAV-gap-vs-TER-gap check
- `fact_ter_vs_returns` → `mart_ter_vs_returns` — TER in the start month vs the next 1/3-year CAGR, within peer groups (plan × category × month): TER fifths, Spearman's rho, within-group slope
- `mart_headlines` — one row per headline number, printed by `fundscope build`, read by the site's home page

**Marts still to build**
- `mart_risk_metrics` — alpha, beta, Sharpe, Sortino, max drawdown (P8)
- `mart_skill_luck` — bootstrap p-values with false-discovery-rate correction (P8)
- `mart_persistence` — quartile transition matrices (P8)
- `mart_behaviour_gap` — time-weighted vs money-weighted returns by category (P9)

---

## 6. Key methods (one line each — details go in LEARN.md as we build)

| Metric | Method |
|---|---|
| Daily return | ln(NAV(t) / NAV(t−1)) between consecutive NAVs, after screening (bad NAV, rebase, equity outlier); compounded into `adj_nav` |
| Rolling CAGR | (end / start)^(365 / days) − 1 on a month-end grid, for every start month; both prices ≤ 7 days old |
| SIP value / XIRR | ₹10,000 at the first NAV on/after the 1st of each month, valued at the month-end price; XIRR by Newton + bisection (365-day year, as Excel) |
| Beat the benchmark | Fund's rolling CAGR > the category index fund's (same plan) over the same window; one class per fund and plan; open-ended funds only |
| Survivorship | SPIVA's rule: the denominator is every fund alive at the window's start; a fund that closes before the end counts as not beating (its return to its last NAV is kept beside the benchmark's) |
| Scorecard summary | Average share over start months (each start month = one investor), start months with ≥ 5 funds; plus the latest window |
| Regular-plan cost | Same SIP, same months, both plans valued on the same month end: SIP value (direct) − SIP value (regular); median over funds whose SIP runs to the last month |
| Twin check | Yearly NAV gap of twins vs their average TER gap, Apr 2023 – Mar 2026 (should be equal) |
| TER vs returns | TER in the start month vs next 1/3-year CAGR, centred on the peer-group mean (plan × category × month); TER fifths (ntile), Spearman's rho with average ranks, pooled within-group slope |
| Alpha / beta | OLS regression of fund excess returns on benchmark excess returns |
| Risk-free rate | Overnight/liquid fund returns as a proxy (decided in P8) |
| Sharpe / Sortino | Mean excess return ÷ volatility (Sortino: downside volatility only) |
| Max drawdown | Largest peak-to-trough fall |
| Skill vs luck | Bootstrap each fund's alpha; Benjamini–Hochberg correction across all funds |
| Persistence | Quartile in period 1 → quartile in period 2, as a transition matrix |
| Behaviour gap | Money-weighted return (using flows from AUM changes) − time-weighted return |

---

## 7. Data quality rules (dbt tests)
- `(scheme_code, date)` unique in `fact_nav_daily`
- NAV > 0 and numeric after cleaning
- Daily moves above ±20% flagged for review (mergers, data errors)
- Every direct plan has at most one regular twin
- Every active fund in a covered category has a benchmark
- Every scheme in `fact_nav_daily` has exactly one `dim_scheme` row, and every AMFI label is in `category_map`
- Row counts logged at every stage, so any drop is visible
- Every growth-like NAV row reaches `fact_return_daily`; `adj_nav` equals the NAV until the first fix; fixes stay rare (P6)
- Rolling and SIP marts agree with the Python reference functions (pytest on fixtures in CI)

- Findings (P7): a beat implies survival; closed funds keep an exit date; each twin pair once; the pair SIPs equal the P6 SIP mart wherever their months coincide; twins' NAV gap matches their TER gap (median ≤ 0.05 points); excluded pairs ≤ 1 %; findings marts agree with `fundscope.metrics.findings` (pytest on fixtures)

*Status: all of these run in `dbt build` (twin and benchmark checks since P5, plus a hand-checked twin seed and minimum match-rate tests; returns checks since P6; findings checks since P7).*

---

## 8. Dashboard pages
1. **Home** — the five headline findings as big numbers with one chart each
2. **Fund report card** — search any fund: returns vs benchmark, risk metrics, regular-plan cost, quartile history
3. **Category heatmaps** — % beating the index by category × window (green heatmap)
4. **Regular vs direct calculator** — pick a fund, an amount, a period
5. **Behaviour gap stories** — silver, small-cap and thematic case studies
6. **Methodology** — every choice explained, with limitations

Style: light theme, serif fonts, green heatmaps. Option to evaluate in P10: DuckDB-WASM, so the browser queries Parquet files directly with no server.

---

## 9. Build parts
Each part ends with: code + tests in the repo, a LEARN.md entry (concepts, why this choice, alternatives), 3–5 interview questions in INTERVIEW.md, and STATUS.md updated. **One chat per part.**

| Part | What gets built | Done when | Hours |
|---|---|---|---|
| P1 | Environment + skeleton: conda env, package, CLI, config, repo on GitHub | `fundscope --help` runs; first push done | 1.5 |
| P2 | NAV archive ingest: download, decompress, SQLite → Parquet, profile | Row counts, date range and scheme count logged | 2 |
| P3 | Scheme metadata: AMFI master, historical categories, TER; parse plan/option | Every scheme has AMC, category, plan, option | 3 |
| P4 | dbt warehouse: staging, dims (SCD1, see DECISIONS), facts, tests | `dbt build` passes all tests | 4 |
| P5 | Matching: direct–regular twins, benchmark map, [RL] proxy tags | Match rates reported; spot-checks pass | 2.5 |
| P6 | Returns engine: daily, rolling CAGR, SIP + XIRR | Unit tests match hand-calculated examples | 3 |
| P7 | Core findings: active vs passive (survivorship-corrected), regular cost, TER vs returns | Findings 1–2 in marts + notebook | 5 |
| P8 | Risk + statistics: alpha/beta, Sharpe, Sortino, drawdown, skill vs luck, persistence | Findings 3–4 in marts + notebook | 5 |
| P9 | Behaviour gap: flows, money-weighted returns, case studies | Finding 5 + three case studies | 3.5 |
| P10 | Dashboard: all six pages | Site runs locally from exported data | 8 |
| P11 | Automation: nightly GitHub Action + Pages deploy | Site updates itself overnight | 2 |
| P12 | Validation: SPIVA cross-check, data-quality report, test coverage | Differences from SPIVA explained | 4 |
| P13 | Showcase: README, demo video, PPT, LinkedIn post, interview bank | Ready to put on the resume | 5 |
| Extra | Power BI version of the dashboard | .pbix in repo | 3 |

**Total ≈ 52 hours.** (Earlier estimate was 55–60; this is the sharper count, with the difference left as buffer.)

---

## 10. Risks and fallbacks
| Risk | Fallback |
|---|---|
| Historical categories missing for closed schemes | Infer from scheme names + raw AMFI headers; flag unknowns |
| Scheme-wise AUM history unavailable | Behaviour gap at category level using AMFI category flows |
| Direct–regular names don't match cleanly | Fuzzy matching on normalised names + same AMC + launch dates; manual review list |
| Archive download too slow on laptop | Run P2 inside GitHub Actions and download the Parquet output |
| NAV adjustments (mergers, splits) | Flag large jumps; exclude flagged days from returns |

---

## 11. Credits
- Data: historical-mf-data by captn3m0 (MIT), AMFI, mfapi.in
- Built with Claude (Anthropic) as a coding partner
