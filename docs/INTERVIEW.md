# Interview questions

Added at the end of every build part: likely questions, with the reasoning behind each answer.

## P1 — Environment + skeleton

**Q: Why package the project instead of keeping a folder of scripts?**
A package gives one installable unit with a single entry point (`fundscope all`), so the nightly job, the tests and a teammate all run exactly the same code. Scripts drift: each one handles paths and settings differently.

**Q: Why the src layout?**
With code in `src/`, Python can't import it from the working directory by accident; tests import the *installed* package. If packaging is broken (a missing file, a wrong entry point), tests fail locally instead of in production.

**Q: How does your pipeline find its data on different machines?**
All paths come from one `Settings` object in `config.py`. The data folder defaults to `data/` and can be moved with the `FUNDSCOPE_DATA_DIR` environment variable — same code on my laptop and in GitHub Actions.

**Q: Why conda and not plain pip/venv?**
Conda pins the Python version itself and installs compiled libraries (DuckDB, PyArrow) as ready-made binaries, which avoids build problems on Windows. dbt-duckdb comes from PyPI inside the same environment. For CI I use plain pip because it's faster on a fresh runner.

**Q: What does your CI check, and why separately from the nightly refresh?**
On every push: lint (Ruff), unit tests (pytest) and a CLI smoke test. It takes under a minute. The nightly job downloads hundreds of MB and rebuilds the warehouse — mixing the two would make every code check slow and let a data-source outage block code changes.

## P2 — NAV archive ingest

**Q: How big is your dataset and how do you load it?**
37.5 million daily NAVs for about 38,000 schemes from April 2006 to today. The source is a 383 MB zstd-compressed SQLite file published daily. I stream-decompress it, read each table in 500k-row batches, and write Parquet with zstd compression: 236 MB on disk, about 90 seconds end to end.

**Q: Why convert SQLite to Parquet instead of querying SQLite directly?**
SQLite is row-oriented and built for transactions; my workload is analytical — scanning a few columns over millions of rows. Parquet is columnar and typed, compresses about 5×, and DuckDB, pandas and Polars all read it natively. It also makes the raw layer immutable: dbt reads files, never a live database.

**Q: What happens if the nightly job runs twice, or crashes halfway?**
It's idempotent: it reads today's release tag from GitHub's redirect and does nothing if the manifest already has it. Every file is written to a `.part` temp file and renamed only when complete, so a crash leaves no half-file that looks valid, and the next run simply redoes the step.

**Q: The source README warns of invalid NAVs like '#N/A'. How did you handle them?**
I didn't clean them at ingest — the raw layer stays faithful. Because SQLite can store text in a FLOAT column, I split it into a numeric column and a text column so nothing is lost. Profiling showed zero such values in this release, but the checks stay in the pipeline so a bad future release is caught, not silently converted to nulls.

**Q: What did profiling tell you about the data?**
No duplicates, nulls or orphan scheme codes, and 626 schemes with no NAVs. The scheme count jumps from about 6,100 in 2012 to 10,500 in 2013 — that's SEBI introducing direct plans, when every fund added a direct twin. It then shrinks — closed-ended plans maturing and mergers after the 2017 recategorisation. That matters for survivorship bias: thousands of schemes no longer exist, and they must stay in the analysis.

## P3 — Scheme metadata

**Q: Where does your category data come from, and what did you find wrong with it?**
From AMFI's raw daily NAV reports, which carry a category heading and the fund house above each block of rows. Before trusting them for history I tested a known fact: HDFC Top 100 was renamed HDFC Large Cap Fund in 2023, yet the 2006 file already used the new name, with "IDCW", a term from 2021. So AMFI regenerates old reports with current metadata: the categories are last-known values, not point-in-time ones. I documented it and modelled `dim_scheme` as one row per scheme instead of pretending to have history.

**Q: How did you get metadata for schemes that closed years ago?**
Closed schemes aren't in today's scheme master, so I used the archive of daily reports. Downloading all 7,500 days (4.6 GB) wasn't needed: I took each month's last file, then for every scheme still unseen, the file for its own last NAV date. Closed-ended FMPs don't report every day, so a fixed sample alone missed 471 of them. 440 files (about 270 MB, 90 seconds) cover all 37,858 schemes with NAVs.

**Q: How do you know your name parser works?**
Since August 2025 AMFI publishes plan and option as separate columns, so for about 7,500 schemes I have both the old-style name and AMFI's answer. Scored on those, the parser gets plan right 99.1 % of the time and option 98.7 %. I score option at growth-vs-IDCW level, because payout and reinvestment share one NAV and don't change returns. The profile also lists sample misses, which is how I found abbreviations like "Gr" and "Wkly".

**Q: AMFI used three different category naming schemes. How do you compare across them?**
A hand-made mapping table (a dbt seed) turns all 111 labels (pre-2018 "Income/Growth", SEBI's 2017 categories, AMFI's 2025 labels) into one canonical category, asset class and vehicle (active, index, ETF, FoF). It's version-controlled and reviewable, and any new label AMFI introduces is logged as unmapped instead of silently becoming null.

**Q: How do you get historical expense ratios?**
AMFI only shows the current TER. An open-source tracker copies that page into git every hour, so its commit history is a TER time series from April 2023. I clone it (10 MB), take the last version of each month with `git show`, and handle both file layouts. One catch: SEBI's 2026 rules changed what "Total TER" includes, and average direct-plan TER jumps from 0.46 % to 0.62 % that month, so comparisons must stay within one layout.

## P4 — dbt warehouse

**Q: Walk me through your data model.**
A star schema in DuckDB built by dbt. The main fact is `fact_nav_daily`, one row per scheme per NAV date — 37.5 million rows from 2006 to today — with the previous NAV date and the day-on-day change attached. Around it: `dim_scheme` (38,430 share classes with last-known name, AMC, category, plan, option and status), `dim_amc`, `dim_category` and `dim_date`. `fact_ter_monthly` holds expense ratios per fund per month. Below the marts is a staging layer that only types and cleans each source; above them, P5 onwards adds matching and findings.

**Q: How do you know the warehouse is right?**
67 data tests run on every build. Keys are unique and not null, every fact row joins to its dimensions, categorical columns only hold allowed values, and every AMFI label must be in my mapping seed. Cross-table tests reconcile row counts — no valid NAV is lost between the source and the fact table — and check that each full year has 225–260 trading days. An audit table prints the row count at every layer after each run, so a drop is visible immediately. The same dbt project also runs in CI on a few hundred fixture rows, so a broken model fails the push.

**Q: Your data has no holiday calendar. How do you know which days the market was open?**
I read it from the data. Liquid funds publish a NAV every calendar day, weekends included, but equity funds only publish when the market traded. So a day counts as a trading day when at least half the month's peak number of equity funds published. It gives 241 to 250 days in every full year. The one non-market day it includes is 31 March 2024, a Sunday, when funds struck a year-end NAV. For return calculations that's the calendar I actually want.

**Q: What did you do with dirty data?**
I flag it, I don't delete it. Staging keeps the original text next to every cleaned value — AMFI's reports contain about 2,900 NAVs like "N.A." or "#DIV/0!" and a few hundred broken ISINs such as a missing leading "I", which I repair. Checking the ISIN's shape down to the check-digit position caught three typos with the letter O instead of zero, which a simple length check had missed in P2. Big NAV jumps — 2,675 of 37.5 million rows, mostly IDCW payouts and mergers — are flagged and listed for review rather than removed, and the build fails only if they exceed 0.1 % of rows, which would mean a broken release.

**Q: Why dbt rather than a Python script?**
Each model is a plain `select` with its dependencies declared through `ref()`, so dbt knows the order, can rebuild just one model and what's downstream of it, and draws the lineage graph for the docs. Tests sit next to the models in YAML and run in the same command. It's also what analytics-engineering teams use, so the project reads the way their own repos do. Python stays where it's stronger — downloads and regex parsing, which are easier to unit-test in pytest.

## P5 — Matching

**Q: How did you match each direct plan to its regular plan?**
In two steps. Names propose: same fund house, same normalised fund name, compatible option — that gives a single candidate for 89 % of direct plans but several for 9 %, because old retail and institutional classes and IDCW frequencies have the same current name. Then the NAVs decide: two share classes of one portfolio move together every day, so I check that their daily returns differ by under 0.2 % on at least 90 % of their first 400 shared days. Between several tracking candidates, the right one is the class whose NAV equalled the direct plan's on launch day — SEBI's direct plans started in January 2013 at the regular plan's NAV. The pairing is one-to-one: 97.5 % of live direct plans matched, 94 % confirmed by NAVs, and eleven hand-checked pairs are a test that must always pass.

**Q: Tell me about a bug you caught in your own matching.**
Fuzzy matching for fixed-maturity plans paired UTI's "Series XXI-XI" with "Series XXI-XII" — two different funds. My NAV check passed because debt NAVs barely move, so almost any two debt funds "track" within 0.2 %. My first fix was a tighter tolerance, but that broke true twins whose NAVs are printed to two decimals near ₹10 — the rounding alone is 0.05 %. The right fix was narrower: fuzzy names must share every series number and Roman numeral. Lesson: fix the specific false positive instead of loosening or tightening everything.

**Q: Your expense ratio data has no scheme code. How did you join it?**
By name, which only matched about 70 % of 2023 rows, because the TER file uses the name the fund had that month while my scheme table has the latest name — and funds get renamed a lot (SEBI's 2024 index rebrand, a wave of renames in July 2026). So I rebuilt each fund's chain of names: from April 2026 the source carries an NSDL scheme code, which proves a rename; before that, a name that stops and a similar name from the same fund house that starts within three months, with nearly the same TER, is the same fund. A recursive query follows each chain to the newest name. Coverage went to 96.6 % for 2023-25 and 99.3 % for 2026.

**Q: What is each active fund benchmarked against, and why an index fund?**
The index fund an investor could actually have bought instead: Nifty 50 for Large Cap, Midcap 150, Smallcap 250, LargeMidcap 250, Nifty 500 for flexi-cap-style categories, and a sector index for sector funds where one exists. An index fund's NAV, like the fund's, includes reinvested dividends and real costs, so the comparison is fair. The catch, which I report rather than hide: outside Large Cap, index funds only exist from 2019, so ten-year comparisons are only possible for Large Cap.

**Q: What did you do with funds that closed?**
Classified why they closed: matured (closed-ended plans), share class closed while the fund lives on (SEBI's 2018 one-plan rule), segregated portfolio, or merged or wound up. The data can't separate a merger from a wind-up — there are no AUM or merger records — and both count the same for survivorship bias, so they share a label. All of them stay in the denominator for the years they existed.

## P6 — Returns engine

**Q: How do you compute a fund's returns when the NAV data has errors?**
I don't delete large moves blindly, because most of them are real: the silver crash of January 2026, the 2009 election-day rally, debt funds writing down DHFL bonds. I looked at the flagged rows and found three kinds of artefact. A one-day spike that reverses the next day is a bad print, so I drop that NAV. A move of exactly ×10 or ×100 is a face-value change or an ETF unit split, so I take out the power of ten and keep the rest of that day's move. And a diversified equity fund that moved more than 20 % away from the whole market on the same day is a data error — the market's best day since 2006 was about +18 %. That fixes 312 of 16.5 million daily steps. Everything else stays, and a review table lists every fix.

**Q: What's the difference between CAGR and XIRR, and when do you use each?**
CAGR is for one lump sum: the steady yearly rate from a start value to an end value. XIRR is for many dated cash flows, like a monthly SIP, where each instalment is invested for a different length of time: it's the rate that makes the present value of all the flows zero. CAGR is time-weighted — it measures the fund. XIRR is money-weighted — it measures the investor's experience. Rolling returns use CAGR; the regular-versus-direct SIP comparison uses XIRR and the rupee value.

**Q: How do you solve for XIRR?**
There's no formula, so it's root-finding. Newton's method uses the slope of the NPV curve and usually converges in five or six steps, but it can jump out of range from a bad starting guess, so I fall back to bisection, which can't fail once the root is bracketed. For 27,000 SIPs at once I vectorised Newton with numpy — one step for every series together, using bincount to sum each series' terms — and bisect only the few series that don't settle. It runs as a dbt Python model, so the SQL pipeline and the tests use the same function.

**Q: How do you know your return numbers are right?**
Three layers. Unit tests against hand calculations — 100 to 200 in three years is 26 %, and Microsoft's documented XIRR example gives 37.34 %. Then two independent implementations: Python reference functions and SQL models, which must agree — in CI on fixture data, and on the full data 18,247 rolling windows and 485 SIPs matched to 15 decimal places. And sanity checks against what's known: a Nifty 50 index fund at about 13 % a year over ten years, a liquid fund at 6–7 %.

**Q: Why month-end rolling returns rather than daily?**
It's the convention in factsheets and SPIVA-style studies, it's 20 times fewer rows, and it handles dead funds cleanly: a month-end price must be at most a week old, so a fund that stopped publishing on the 10th gets no price on the 31st. Every window starting at every month end gets a row, so a fund's record doesn't depend on the date you look at it.

**Q: Tell me about a bug you found in this part.**
My outlier rule compared each fund's move with the market's move that day. A fund whose previous NAV was seven days earlier showed +25 %, and the rule flagged it — but its step spanned 18 May 2009, when the market jumped 17 % in a day. Comparing a 7-day move with a 1-day move was the bug. I turned the market's daily median into a running index and compared each fund with the market's move over exactly the same span, using as-of joins. A second one: two builds disagreed by one fund, because `arg_max` breaks ties arbitrarily; a full `row_number()` ordering made the build deterministic.

## P7 — Core findings

**Q: How did you measure whether active funds beat index funds?**
For every month end since 2006, I take every open-ended active equity fund alive that month and compare its CAGR over the next 1, 3, 5 or 10 years with an index fund of its own category — the Nifty 50 fund for large caps, the Midcap 150 fund for mid caps, the Nifty 500 fund for flexi caps, and so on. Direct plans are compared with the index fund's direct plan and regular with regular, so costs are like for like, and each fund counts once per plan. Then I average the share that beat the benchmark over all the start months. Rolling windows matter because a one-date answer depends on where the market happened to be that day: for large caps, the share beating the Nifty 50 over 3 years swung from 90 % to under 10 % and back.

**Q: What is survivorship bias, and how much did it matter here?**
Funds that do badly get merged into other funds or wound up, so a study that looks only at funds alive today sees the winners. I fix the denominator at the start of each window: a fund that closed before the end stays in and counts as not beating — the rule S&P uses in SPIVA. For large-cap regular plans over 10 years, 30 % of funds closed; counting only survivors, 59 % beat the index fund; counting everyone, 42 %. I also kept each closed fund's return up to its last NAV: across all windows, 51-60 % of the funds that closed were behind the benchmark when they closed.

**Q: How did you compute what the regular plan costs, and how do you know it's right?**
Direct and regular plans of a fund hold the same portfolio, so I matched them as twins and ran the same Rs 10,000 monthly SIP in both: same months, each plan's own NAV, valued on the same day. Over the last 10 years — Rs 12 lakh invested — the median active equity fund's regular plan ended Rs 1.64 lakh behind, 6 % of the direct plan's value, about 1.15 % a year of return; since January 2013 it's Rs 4.29 lakh. Two checks: the SIP values agree with my separate SIP mart (a dbt test) and with the Python reference to 15 decimal places, and over 2023-26 each pair's NAV gap matches its expense-ratio gap — median difference 0.004 percentage points across 337 active equity pairs. The only thing between twins is the fee, and the data shows exactly that.

**Q: Your share of active funds beating the index is higher than SPIVA's. Why?**
Mostly the benchmark. SPIVA compares with the index's total return; I compare with an index fund an investor could actually buy, which pays its own fee and tracks with some error — an easier target. Large-cap funds may also hold 20 % outside the top 100, and in the recent windows mid and small caps beat the Nifty 50, which flatters them against a Nifty 50 benchmark; against the Nifty 100 fund since 2019, the direct-plan numbers move by a few points. And outside large caps my benchmark history starts in 2019, so those categories mostly reflect one strong market. P12 lines my numbers up against SPIVA's report by report and explains each difference.

**Q: Does paying a higher expense ratio buy better returns?**
No. Within each peer group — same category, same plan, same month — I split funds into fifths by expense ratio and looked at the next year's return. Among direct plans the costliest fifth did 0.48 points a year worse than its peer average and the cheapest 0.30 points better; Spearman's rho is −0.09 and two-thirds of peer groups have a negative correlation. Among regular plans there's no relationship at all. The caveat is the short record — TER history only starts in April 2023 — so it's one market regime with overlapping windows; P8 adds significance tests. The cleaner experiment is the twin comparison: the same portfolio at a higher price always did worse.

**Q: Tell me about a problem you hit in this part.**
Two. A model that needed four start and end prices per pair took 100 seconds: DuckDB planned the as-of joins as a scan of the 16-million-row return table. A banded equi-join — same fund, NAVs in the 31 days up to the date, take the latest — does the same job in under a second, and the result matched. The second was a statistics trap: the median of "return minus peer median" came out exactly zero for four of five cost groups, because every odd-sized peer group contributes one fund that is exactly the median. I switched to centring on the peer mean, which also turns the pooled regression slope into a proper within-group slope, and added the average peer percentile as a robust measure.
