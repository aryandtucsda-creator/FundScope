# Learn later

Concepts used in each milestone, so later study is targeted. Format: **concept** — where it's used — why it matters.

## Stage 2 (setup decisions)
- **DuckDB** — the warehouse — an analytical database that runs SQL directly on large files, with no server to manage
- **dbt (data build tool)** — `transform/` — builds the pipeline as layered SQL models with tests; appears in many analytics-engineering job posts
- **Direct vs regular plans** — core question 2 — the regular plan pays a distributor commission through a higher expense ratio
- **Rolling returns** — core question 1 — returns measured over every possible N-year window, not from one lucky start date
- **GitHub Actions** — nightly refresh — free automation that runs scripts on GitHub's servers on a schedule

## P1 — Environment + skeleton
- **Conda environment (`environment.yml`)** — project setup — pins Python and libraries so the project runs the same on any machine; alternatives: venv + requirements.txt, uv, Poetry
- **`pyproject.toml`** — packaging — the modern single file for a Python project's metadata, dependencies and tool settings (replaces setup.py)
- **src layout + editable install** — `src/fundscope/` — code is imported as an installed package, so tests can't accidentally pass by importing loose files; `-e` means edits apply without reinstalling
- **Console script entry point** — `[project.scripts]` — how `fundscope` becomes a terminal command that calls `fundscope.cli:main`
- **argparse subcommands** — `cli.py` — one program with several verbs (`ingest`, `build`…), like `git commit` / `git push`
- **Configuration via environment variables** — `config.py` — settings change per machine without touching code (one of the "12-factor app" rules)
- **pytest fixtures** (`tmp_path`, `monkeypatch`, `capsys`, `caplog`) — `tests/` — temporary folders, fake environment variables, and captured output/logs for tests
- **Ruff** — lint + format — a fast linter and formatter replacing flake8, isort and black
- **GitHub Actions CI** — `.github/workflows/ci.yml` — every push is tested on a clean Linux machine; the badge in the README shows it
- **`.gitattributes` line endings** — Windows writes CRLF, Linux LF; normalising avoids whole-file diffs

## P2 — NAV archive ingest
- **Parquet** — `data/raw/nav_archive/*.parquet` — columnar file format: stores each column together and compresses it, so 1.2 GB of SQLite became 236 MB and analytical queries read only the columns they need; alternatives: CSV (no types, big), Feather/Arrow IPC (fast, less compression)
- **zstd (Zstandard) streaming decompression** — `decompress()` — reads and writes in 1 MB chunks, so memory stays flat however big the file
- **SQLite type affinity** — `nav` query — a column declared FLOAT can still hold text; `typeof()` shows what's really stored
- **Batching / `fetchmany`** — `_batches()` — process 37.5 M rows 500k at a time instead of loading everything into memory
- **Apache Arrow (PyArrow)** — record batches + ParquetWriter — the in-memory columnar format that pandas, DuckDB and Polars all share
- **Idempotent pipelines** — manifest + release tag — running the same step twice gives the same result and does no extra work; essential for scheduled jobs
- **Atomic writes (`.part` + rename)** — download, decompress, Parquet — a rename is all-or-nothing, so readers never see a half-written file
- **Data profiling** — `profile()` — row counts, ranges, nulls, duplicates and referential checks before modelling, so surprises show up early
- **HTTP redirects** — `resolve_latest()` — GitHub's `/releases/latest/download/…` answers with a 302 whose `Location` names the real release tag
- **Mocking in tests (`monkeypatch`)** — `test_run_end_to_end…` — replace the network call with a fake so tests run offline and fast

## P3 — Scheme metadata
- **Retroactive relabelling (restated history)** — `metadata/build.py` — a source can rewrite the past with today's values; always ask "is this value as of *then*, or as of *now*?" before using it for history. Test it with a known fact (a fund renamed in 2023 showing its new name in 2006)
- **Slowly changing dimensions (SCD Type 1 vs Type 2)** — `dim_scheme` (P4) — Type 1 overwrites with the latest value, Type 2 keeps one row per period. We dropped Type 2 because the source has no true point-in-time categories
- **Survivorship bias** — closed schemes in snapshots — funds that died are usually the losers; dropping them makes the survivors look better than the average investor's experience
- **Sampling a time series smartly** — month-end + gap-fill days — 440 of 7,558 files cover every scheme, because categories change rarely; the gap-fill step targets exactly the schemes a fixed sample misses
- **Content-addressed change detection (git blob SHA)** — `amfi_daily.run()` — a file's SHA changes only when its bytes change, so we re-download only corrected files
- **Git history as a dataset ("git scraping")** — `ingest/ter.py` — a scraper that commits a file every hour turns `git log` into a time series; `git show <sha>:data.csv` reads any past version
- **Bare git clone** — `tracker.git` — history only, no working files; enough for `log` and `show`
- **Seeds (dbt) / mapping tables** — `transform/seeds/category_map.csv` — small hand-maintained CSVs that are version-controlled and loaded like tables; ideal for code→label maps
- **Regex-based entity parsing** — `metadata/parse.py` — split, classify segments, peel suffixes; plus a fallback when the text has nothing to parse
- **Evaluating a heuristic against ground truth** — parser vs AMFI's Plan/Option columns — measure accuracy wherever the true answer exists; report it, and list the misses so they can be fixed (plan 99.1 %, option 98.7 %)
- **Granularity of evaluation** — `option_group` — score at the level that matters for the analysis (growth vs IDCW), not finer distinctions that don't change returns (payout vs reinvestment)
- **Concurrent downloads (ThreadPoolExecutor)** — `_fetch_all()` — network-bound work runs 8 requests at a time; Python threads are fine here because they wait on I/O, not CPU (the GIL)
- **Window functions with `QUALIFY` and `IGNORE NULLS`** — latest row per scheme — DuckDB's `QUALIFY row_number() … = 1` keeps one row per group without a subquery; `first_value(x IGNORE NULLS)` skips blanks
- **Testing with fakes** — `FakeSession`, a throwaway local git repo — tests exercise the real code paths with no network

## P4 — dbt warehouse
- **dbt (data build tool)** — `transform/` — SQL `select` statements become tables/views in dependency order; `ref()` and `source()` build the lineage graph, and `dbt build` runs seeds, models and tests together; alternatives: plain SQL scripts, SQLMesh, Dataform
- **Layered modelling (staging → marts)** — `models/staging`, `models/marts/core` — staging = one model per source, only typing/cleaning/renaming; marts = business shapes (dims, facts). Every later part builds on marts, never on raw files
- **Materializations (view vs table)** — `dbt_project.yml` — a view is a saved query (free, always fresh), a table stores the result (fast to read); incremental models are the next step when rebuilds get slow
- **Star schema: facts and dimensions** — `fact_nav_daily` + `dim_scheme`/`dim_date`… — facts hold measurements at a declared grain ("one row per scheme per day"), dimensions describe them; queries join a fact to the dims they need
- **Grain** — every model's header comment — say exactly what one row means before writing SQL; most data bugs are grain bugs (accidental duplicates after a join)
- **Natural vs surrogate keys** — DECISIONS P4 — a natural key comes from the source (scheme_code); a surrogate is made up (hash or integer). Surrogates matter for SCD Type 2 or unstable source keys; we have neither
- **Date dimension** — `dim_date` — one row per calendar day with every attribute you would otherwise recompute (financial year, quarter, trading day, last trading day of month for month-end returns)
- **Inferring a calendar from data** — `is_trading_day` — liquid funds publish NAVs on weekends, equity funds don't, so equity NAV counts reveal market days; checked by a test (225–260 per year)
- **Window functions over partitions** — `lag() over (partition by scheme_code order by nav_date)` in `fact_nav_daily` — previous row per scheme in one pass over 37.5 M rows (~30 s)
- **dbt data tests** — `_core.yml`, `tests/` — generic tests (unique, not_null, accepted_values, relationships) on columns; singular tests are SQL that must return zero rows; `severity: warn` for checks that should alert but not stop the pipeline
- **Referential integrity** — `relationships` tests — every scheme in the fact exists in `dim_scheme`, every AMFI label exists in the seed; a new AMFI label fails the build instead of becoming a silent null
- **Custom generic tests and macros (Jinja)** — `tests/generic/`, `macros/cleaning.sql` — reusable SQL with parameters; `{% set %}…{% endset %}` captures SQL text into a variable
- **Reconciliation / row-count audit** — `audit_row_counts`, `assert_fact_nav_keeps_every_valid_row` — counts at every layer prove nothing was lost or duplicated between source and fact
- **Flag, don't delete** — `is_valid`, `is_large_move`, `qa_nav_large_moves` — keep suspicious rows visible with a reason; decide what to exclude where the analysis needs it
- **ISIN structure** — `clean_isin` — 2-letter country + 9-character issuer/security code + 1 check digit; the check-digit position alone caught 3 typos (letter O for zero) that a length check missed. Next step: validate the check digit (Luhn on the letters-to-digits string)
- **dbt project variables (`vars`)** — thresholds live in `dbt_project.yml` and can be overridden per run (`--vars`), which is how the fixture test relaxes the large-move limit
- **Running dbt from Python (dbtRunner)** — `transform.py` — the same as the `dbt` command but returns a result object; needed so one CLI drives the whole pipeline
- **DuckDB memory limit and spilling** — `profiles.yml` — DuckDB writes intermediate results to disk when a query exceeds `memory_limit`; the full build ran in a 1.2 GB cap
- **Integration test on fixture data** — `tests/test_transform.py` — tiny hand-made Parquet files shaped like the real ones, a real `dbt build`, then asserts on the warehouse; catches SQL bugs that unit tests can't

## P5 — Matching
- **Entity resolution (record linkage)** — `int_twin_candidates`, `int_ter_fund_links` — deciding when two records are the same real thing; standard shape: *block* (cheap filter: same AMC) → *compare* (similarity features) → *decide* (rules or a model) → *evaluate* (spot checks, match rates)
- **Blocking** — joining only within the same AMC (and option) — turns millions of possible pairs into ~17k candidates; the main trick that makes matching fast
- **String similarity (Jaro–Winkler)** — fuzzy names, TER renames — 0–1 score that rewards a shared prefix (good for names that start with the fund house); alternatives: Levenshtein, token-set ratio, TF-IDF cosine
- **Behavioural evidence beats names** — daily-return tracking — two share classes of one portfolio move together every day; using what the data *does* rather than what it's *called* is the strongest signal in matching
- **Log returns** — `ln(NAV_t) − ln(NAV_t−1)` — add across days, so a ratio of NAVs becomes a difference; used for tracking and drift
- **One-to-one assignment** — mutual first choice in two rounds — a cheap stand-in for the Hungarian algorithm (optimal assignment); good enough when most entities have one clear match
- **Precision vs recall** — the FMP series bug: loosening rules raised recall but paired wrong funds; tightening the tolerance to 0.05 % lost true twins (NAV rounding). Pick the rule that fixes the specific false positive
- **Recursive CTEs** — `with recursive` in `int_ter_fund_links` — follow a chain (old name → newer name → newest) of unknown length in SQL
- **Seeds as configuration** — `index_catalog`, `benchmark_rules`, `legacy_category_rules`, `proxy_rules` — judgement calls in CSV: readable, diffable, tested
- **Benchmarks and SEBI categories** — `int_benchmark_map` — each SEBI equity category has a natural index (Large Cap → Nifty 50/100, Mid → Midcap 150, Small → Smallcap 250); SEBI requires funds to report against a TRI (total return index)
- **Total return vs price index** — why an index *fund* is the benchmark here — a fund's NAV includes reinvested dividends like a TRI, so fund-vs-index-fund is fair; a price index would flatter active funds
- **Survivorship bias, part 2** — `closure_type` — matured, merged and wound-up funds must stay in the denominator for the windows they existed; knowing *why* they closed lets findings say which closures were failures
- **SCD and renames** — TER chain — a "slowly changing" name breaks joins on names; stable identifiers (NSDL code) or reconstructed chains fix it
- **Regex with word boundaries** — `\b(it)\b` vs plain `it` — without boundaries "it" matches "equity"; also stripping the fund house name (`fund_label`) before name rules
- **Data-quality gates as tests** — `assert_live_direct_twin_rate`, `assert_ter_match_rate` — a match rate falling below a floor fails the build: catches a broken release or a regression in matching

## P6 — Returns engine
- **Simple vs log returns** — `simple_returns`, `log_returns`, `fact_return_daily.log_return` — simple returns compound by multiplying, log returns add; the index is `first NAV × exp(sum of log returns)`, so a whole history is one running sum in SQL
- **Total-return index** — `adj_nav` — a growth NAV already reinvests everything, so its index *is* the total return; an IDCW NAV is a price return (payouts leave the NAV), which is why findings use growth classes
- **CAGR** — `cagr()`, `mart_rolling_returns.cagr` — `(end/start)^(365/days) − 1`: the steady yearly rate that gets you from start to end; uses actual days, 365-day year
- **Rolling returns** — `rolling_cagr()`, `mart_rolling_returns` — every window of N years, not just "the last N years": a fund's record no longer depends on the day you happen to look; the base of SPIVA-style "% of funds beating the index"
- **Month-end grid + staleness** — `fact_nav_monthly.has_month_end_price` — price = last NAV on or before month end, only if ≤ 7 days old; a dead fund can't be priced on a date it didn't exist
- **SIP and rupee-cost averaging** — `sip_purchases()`, `fact_sip_cashflows` — a fixed amount buys more units when the NAV is low; the 10 → 12.5 → 8 → 10 test case makes money though the NAV ends where it started
- **XIRR / money-weighted return** — `xirr()`, `mart_sip_returns.xirr` — the rate that makes the present value of dated cash flows zero; Excel's XIRR; the right return for SIPs (each instalment is invested for a different time). Contrast with CAGR, a time-weighted return
- **Root finding: Newton vs bisection** — `xirr()`, `_bisect()` — Newton uses the slope and converges in a few steps but can overshoot; bisection always works once the root is bracketed but is slow; production code uses Newton with a bisection fallback (scipy's `brentq` is the polished version)
- **Vectorising across groups** — `xirr_many()` with `np.bincount(codes, weights=…)` — one Newton step for 27 k series at once instead of a Python loop per series
- **dbt Python models** — `mart_sip_returns.py` — `def model(dbt, session)` returns a DataFrame; dbt-duckdb runs it in-process; use for what SQL can't do neatly (root-finding, ML), keep set-based work in SQL
- **Anomaly screening with domain rules** — `fact_return_daily.anomaly` — reversal spike (bad print), power-of-ten rebase (face value / unit split), outlier vs market (data error); keep real extremes (crashes, credit events). Each rule came from looking at the flagged rows, not from a threshold picked in advance
- **Robust market proxy** — median daily return of all active equity funds, chained into an index — the median ignores the few broken funds it is meant to catch (a mean would be dragged by them)
- **As-of joins** — `asof left join … on c.nav_date >= m.nav_date` — "the latest value on or before this date": a Sunday NAV takes Friday's market level; also used for sibling start/end prices
- **Like-for-like comparison windows** — the 7-day-gap bug — compare a fund's move with the market's move over *the same span*, or a fund that missed the 18 May 2009 rally day in its data looks broken
- **Calibrating a classifier on known labels** — sibling drift: IDCW classes (known) vs growth classes (known) set the 2.5 %/yr cut-off, with its false-positive rate (0.5 %) measured, before applying it to the unknowns
- **Determinism** — `qualify row_number() over (… order by overlap desc, same_plan desc, sibling_code)` — `arg_max` with ties picks any row, so two builds disagreed by one fund; always give a full tie-break order
- **Reference implementation + cross-check** — Python functions tested by hand, SQL tested against Python (fixtures in CI, 18 k windows on full data) — two independent implementations agreeing is strong evidence both are right
- **Day-count conventions** — 365 (Excel XIRR, AMFI) vs 365.25 vs Actual/Actual — matters for matching published numbers to the decimal; pick one, write it down

## P7 — Core findings
- **Survivorship bias** — `fact_active_vs_passive.status`, `mart_active_vs_passive.share_beating_survivors_only` — a study of today's funds only sees the winners: losers get merged away. Large-cap regular plans over 10 years: 59 % "beat the index" counting survivors, 42 % counting everyone alive at the start. Fix: fix the denominator at the start of each window
- **The SPIVA scorecard method** — S&P's active-vs-passive reports: equal-weighted fund counts, one share class per fund, the starting opportunity set as denominator, only surviving outperformers in the numerator. Read one SPIVA India report end to end before P12
- **Benchmark choice** — index *fund* vs the index itself (TRI): an index fund pays a fee and tracks with error, so it is an easier target; Nifty 50 vs Nifty 100 for large caps; matching the plan (direct vs direct) keeps costs like for like
- **Rolling-window scorecards** — average over start months vs the latest window: the average describes "an investor who picked a fund in any month"; the latest is what a dated report prints and moves a lot with the market (the latest 3-year window looks great for active funds because the Nifty 50 lagged)
- **De-duplicating share classes** — `qualify row_number() over (partition by fund, plan, month order by …) = 1` — one vote per fund, with a full tie-break order so every build picks the same class
- **Natural experiments** — direct and regular twins hold one portfolio at two prices, so their return gap *is* the price of the regular plan — no model, no confounders. The check that their NAV gap equals their TER gap (0.004 points) proves both the twin matching and the TER matching at once
- **Compounding of costs** — a ~1 %/yr fee gap on a growing pot: Rs 477 after one year of a SIP, Rs 1.2 lakh after ten, Rs 3.8 lakh after fourteen (HDFC Flexi Cap). The rupee gap grows faster than the money invested
- **Gaps and islands** — `fact_regular_cost_cashflows` — consecutive months share `month number − row_number()`; group by it to find unbroken runs (here: the longest run of months in which both plans had a SIP price)
- **Rank correlation (Spearman's rho)** — `fundscope.metrics.findings.spearman`, `fact_ter_vs_returns.ter_rank` — Pearson's correlation of ranks, ties get their average rank; robust to outliers, measures "costlier funds rank lower?" rather than a straight line
- **Quantile sorts** — `ntile(5) over (partition by peer group order by ter, scheme_code)` — the classic finance way to ask "do the cheapest fifth beat the costliest fifth?"; sort within peers, not across the whole market
- **Within-group (fixed-effects) slope** — centre x and y on their group means, then one pooled OLS slope (`regr_slope`) — equals the slope you get by giving every peer group its own intercept: compares funds only with their own peers
- **Mean vs median traps** — the pooled median of "return minus peer median" sat exactly on 0 for regular plans: every odd-sized group contributes one exact 0. Centre on the mean, or use percentiles
- **Pooled "All" rows** — union the rows twice (once with their own group, once as "All") instead of `grouping sets` when later steps (thresholds, medians) must treat both levels the same way
- **Singular dbt tests as invariants** — `tests/assert_regular_cost_matches_sip_returns.sql` (two independent builds of the same SIP must agree), `assert_twin_nav_gap_matches_ter_gap.sql` (a domain law), `assert_regular_cost_exclusions_are_rare.sql` (a guard rail)
- **As-of join performance** — the same as-of join ran in 0.7 s or 100 s depending on the plan DuckDB picked; a banded equi-join (`on code = code and date between d - 31 and d`, then `arg_max`) is predictable. Read `EXPLAIN` output when a query is slow
- **A headline mart** — `mart_headlines` — compute every published number in the pipeline, never by hand: the CLI, the website and the LinkedIn post all read the same row
- **Notebooks as reports** — read-only connection (a DuckDB file has one writer), committed outputs so GitHub renders the charts, one helper module for style so every chart looks the same
- **Chart choices** — heatmap (one hue, light→dark) for a category × window table; lines for a share over time with a 50 % reference; grouped bars with direct labels for two series; a scatter with the y = x line for "do two measures agree?"
