# Data profile — NAV archive

*Release `v2026.12.17` of historical-mf-data, profiled 17 Dec 2026 by `fundscope ingest`.
The full numbers are regenerated on every run in `data/raw/nav_archive/profile.json`.*

## Size
| Table | Rows | Parquet |
|---|---|---|
| `nav` | 37,507,500 | 235 MB |
| `schemes` | 38,484 | 0.5 MB |
| `securities` | 35,437 | 0.3 MB |

Download 383 MB (zstd) → SQLite 1.21 GB → Parquet 236 MB. Conversion ≈ 90 s, profile ≈ 17 s.

## Coverage
- **Dates:** 1 Apr 2006 → 16 Dec 2026, all in `YYYY-MM-DD` text form
- **Schemes with NAVs:** 37,858; another 626 schemes are listed with no NAV at all
- **Schemes active per year** jump from 6,134 (2012) to 10,550 (2013), when SEBI introduced direct plans (January 2013) and every fund added a direct twin. They peak at 13,176 (2014), then fall to 7,707 (2023) — likely closed-ended plans maturing plus mergers after SEBI's 2017–18 recategorisation (to confirm in P3 with categories).

## Quality
| Check | Result |
|---|---|
| NAV stored as text (e.g. `#N/A`) | 0 |
| NAV null | 0 |
| NAV ≤ 0 | 0 |
| Duplicate (scheme, date) | 0 |
| NAV scheme codes missing from `schemes` | 0 |
| Malformed ISINs (not `IN` + 10 characters) | 0 |

The SQLite release is already cleaner than the raw AMFI files its README warns about: the invalid NAV strings and ISINs appear in the raw `data/` folder of the archive (used in P3), not here. Staging (P4) still tests for them, so a bad release can't slip through silently.

## Open questions for later parts
- ~~`securities.type` 0 vs 1~~ — answered in P3: 0 = growth / IDCW-payout ISIN, 1 = IDCW-reinvestment ISIN (archive README).
- Not checked yet: large one-day jumps (mergers, NAV resets) — P4 data test.
- ~~No category, plan or AMC information here~~ — added in P3, below.

---

# Data profile — scheme metadata (P3)

*Built 17 Dec 2026. Regenerated on every run in `data/interim/scheme_meta_profile.json`.*

## Sources
| Step | Source | What we take | Size |
|---|---|---|---|
| `amfi` | historical-mf-data `data/YYYY/MM/DD.csv` (AMFI's raw daily reports) | 440 of 7,558 days: 249 month-ends + gap-fill days | 2.23 M rows, 63 MB Parquet (≈270 MB downloaded) |
| `ter` | india-mutual-fund-ter-tracker git history | last commit of each month, Apr 2023 → Dec 2026 | 45 snapshots, 81,382 rows |
| `meta` | both of the above + `nav.parquet` + `category_map.csv` | one row per scheme | 38,430 schemes |

## Coverage
| Check | Result |
|---|---|
| Schemes with NAVs that have metadata | **37,858 of 37,858** |
| …with AMC | 100 % (76 AMCs ever; 55 with a NAV in Dec 2026) |
| …with category (canonical) | 100 % — all 111 AMFI labels mapped |
| …with plan | 100 % (direct 12,630 · regular 25,800) |
| …with option | 95.9 % — 1,594 unknown (mostly closed FMPs and ETFs whose names carry no option; 613 are their fund's only share class) |
| Name parser vs AMFI's own columns | plan **99.1 %** of 7,523 · option **98.7 %** of 7,423 (growth / IDCW / bonus level) |
| Schemes with a NAV in Dec 2026 | 8,787 |

## What the source really is
- **Retroactively relabelled.** AMFI regenerates old reports from its *current* scheme master. The 2006 files call HDFC Top 100 "HDFC Large Cap Fund - IDCW Option" (renamed 2023; "IDCW" dates from 2021), and AMC names are current too ("Nippon India" back to 2006). Categories are therefore **last known**, not point-in-time.
- **Three label generations**, mapped in `transform/seeds/category_map.csv`:
  - *legacy* — schemes that closed before SEBI's 2018 recategorisation keep "Income", "Growth", "Balanced"… (26,517 schemes; mostly closed-ended FMPs)
  - *sebi2017* — "Equity Scheme - Large Cap Fund" etc. (7,534)
  - *amfi2025* — from the Aug 2025 files: "Equity Schemes - Large Cap Fund", "Index Funds - Equity Funds"… (4,379). The same files add separate Plan and Option columns and shorten the name to the bare fund name.
- 3,620 schemes carry more than one label across snapshots (mainly the 2025 relabel).
- Closed-ended plans don't report every day: 471 schemes were in no month-end file and needed gap-fill days.
- Newer files sometimes leave the name blank for schemes being wound down (40 schemes); the latest non-blank name is used.

## Mix
| | |
|---|---|
| Structure | Close 23,473 · Open 14,855 · Interval 102 |
| Asset class | Debt 30,413 · Equity 6,222 · Hybrid 1,390 · Commodity 223 · Solution-oriented 182 |
| Vehicle | active 35,467 · index 1,509 · FoF 1,040 · ETF 414 |
| Active equity, live Dec 2026 | Sectoral/Thematic 1,030 · ELSS 233 · Flexi 188 · Large 158 · Large & Mid 152 · Small 146 · Mid 135 · Multi 128 · Focused 114 · Value 104 · Dividend Yield 50 · Contra 24 |

## TER
- Rows are per **fund** (Regular and Direct columns side by side), keyed by name (v1) or NSDL scheme code (v2), never by AMFI scheme code. 2,178 of 2,209 December 2026 names match a live `fund_name` exactly (case-insensitive) — P5 does the rest.
- Layout change in **April 2026**: SEBI's new breakup (BER + brokerage + transaction cost + statutory levies). Average direct TER goes from 0.46 % (Mar) to 0.62 % (Apr), and regular from 1.11 % to 1.26 %, because the total now includes costs that were outside it. Compare within one layout.
- Regular minus direct is about 0.65 percentage points on average in every month — the gap that Finding 2 prices in rupees.
- No TER history before April 2023 in this source.

## Known limits (carried to later parts)
- 1,381 equity funds closed before 2018 have only the legacy "Growth" label, with no large/mid/small split (P5).
- Index funds and "Other ETFs" under the 2017 label don't say equity or debt; asset class is inferred from the name (gilt, SDL, bond, PSU… → debt; gold/silver → commodity).

---

# Data profile — warehouse (P4)

*First full `dbt build`, 17 Dec 2026: 82 nodes (1 seed, 14 models, 67 tests), all passing, ~75 s with a 1.2 GB memory cap. The counts are rebuilt every run in `audit.audit_row_counts`.*

## Row counts
| Layer | Model | Rows | Schemes |
|---|---|---|---|
| source | nav_archive.nav | 37,507,500 | 37,858 |
| staging | stg_nav | 37,507,500 | 37,858 |
| core | fact_nav_daily | 37,507,500 | 37,858 |
| core | dim_scheme | 38,430 | 38,430 (live 8,803 · closed 29,055 · no NAV 572) |
| core | dim_amc | 76 (55 live) | |
| core | dim_category | 57 | |
| core | dim_date | 7,565 days, 1 Apr 2006 → 16 Dec 2026 | |
| source → core | ter_monthly → fact_ter_monthly | 81,383 → 80,988 | |

Warehouse file: ~550 MB.

## What the tests and flags found
| Check | Result |
|---|---|
| Invalid NAVs in the archive | 0 (no row dropped between source and fact) |
| Day-on-day NAV moves above 20 % | 2,675 rows in 2,275 schemes (0.007 %); 72 % are IDCW share classes (payouts), 101 follow a gap of over 30 days — review list `audit.qa_nav_large_moves` |
| Trading days per full year | 241–250 (average 246 over 2007–2025); one non-market day included: Sun 31 Mar 2024 (FY-end NAV) |
| ISINs in the archive failing the shape check | 3 (`INF761K01AIO`-style: letter O in the check-digit place) |
| AMFI daily reports: ISINs repaired / unusable | 238 repaired (lost or doubled leading I, lower case) / 358 unusable ("-", "NA") |
| AMFI daily reports: NAV text not a number | 2,915 ("N.A.", "#N/A", "-", "#DIV/0!", "B.C."); 22 with thousands commas parsed |
| TER: duplicate fund rows in a month | 395 extra rows in 392 fund-months, nearly all identical; one kept |
| TER outside 0–3 % on the SEBI-capped figure | 0 (v2 *totals* reach 45 % for 17 rows — transaction costs on tiny ETFs; kept, but don't average v2 totals blindly) |
| Every AMFI label in `category_map` | yes (111 labels, 2.23 M report rows) |

## Notes for later parts
- `dim_scheme.status = closed` mixes matured, wound-up and merged schemes: P5/P6 separate mergers using the large-move list and name matching.
- `fact_ter_monthly` is per fund; P5 links `fund_key` to direct/regular scheme codes.

---

# Data profile — matching (P5)

*First build of `models/intermediate/`, 18 Dec 2026: 8 tables, 41 new data tests, all passing (~15 s on top of the P4 build). The rates below are rebuilt every run in `audit.audit_match_rates` and printed by `fundscope build`.*

## Match rates
| Area | Measure | Matched | Of | Share |
|---|---|---|---|---|
| Twins | live direct plans (not ETFs) with a regular twin | 3,966 | 4,068 | **97.5 %** |
| Twins | closed direct plans with a regular twin | 7,946 | 8,406 | 94.5 % |
| Twins | direct plans with a **NAV-confirmed** twin | 11,730 | 12,474 | 94.0 % |
| Twins | live regular plans (alive after 2013) with a direct twin | 3,952 | 4,359 | 90.7 % |
| TER | fund-months linked to a fund, 2023-25 | 53,469 | 55,354 | **96.6 %** |
| TER | fund-months linked to a fund, 2026 | 25,443 | 25,634 | 99.3 % |
| Benchmark | active equity share classes with a benchmark | 3,398 | 4,256 | 79.8 % |
| Benchmark | … of those, by their own category or sector index | 2,778 | 3,398 | 81.8 % |
| Category | legacy "Growth" equity funds given a category from their name | 599 | 1,381 | 43.4 % |

## Twins (`int_twin_candidates` → `int_twin_pairs`)
- **Names alone are not enough.** Same AMC + fund name + option gave exactly one regular candidate for 89 % of direct plans, two or more for 9 % (SBI Liquid Fund has four regular IDCW classes: retail and institutional plans, and frequencies AMFI's current names no longer print), none for 7 %.
- **NAVs settle it.** Over the first 400 shared days, true twins' daily returns differ by under 0.2 % on 98–100 % of days; the start NAV ratio picks between several tracking candidates (Jan 2013 direct plans launched at exactly the regular NAV — SBI Liquid's twin is the class with ratio 0.0000).
- **Confidence:** high 11,196 (NAV-confirmed, exact name, mutual first choice) · medium 637 · low 79. 221 pairs come from fuzzy names (mostly fixed-maturity plans whose two plans are spelt differently, e.g. "Kotka FMP" vs "Kotak FMP").
- **Fixed on the way:** fuzzy matching first paired *different* UTI fixed-term series (XXI-XI with XXI-XII): debt NAVs move too little for the NAV test to tell them apart. Fuzzy names now must share every series number and numeral.
- Unpaired live directs (102) are mostly direct-only share classes (unknown option, new IDCW variants) and a few renamed funds whose regular name differs.
- **Review list:** 146 confirmed pairs where direct trails regular by over 0.5 %/yr (`direct_lags_regular`) — not possible over long windows for true twins; to check in P6.
- **Spot checks:** 11 hand-checked pairs in `seeds/twin_spot_checks.csv` (HDFC Large Cap, Parag Parikh Flexi Cap, SBI Liquid, HDFC Gilt…) are a dbt test: matching must always return them.

## TER (`int_ter_fund_links` → `int_ter_matched`)
- Exact names matched only ~70 % of 2023 fund-months, because TER rows carry the name *of that month* and `dim_scheme` the *last known* name (Frontline Equity → Large Cap, "S&P BSE" → "BSE", Tax Advantage → ELSS Tax Saver, SEBI's July 2026 wave of "Duration" → "Term" renames).
- Rename chains: 259 old names linked through NSDL scheme codes (Apr 2026 on), 259 through name + TER continuity. Result: 2,376 TER names match exactly, 446 through a rename, 104 on a looser name key; 126 stay unmatched.
- `int_ter_matched`: 321,474 rows, 9,548 schemes, Apr 2023 → Dec 2026; each share class carries its own plan's TER.

## Benchmarks (`int_benchmark_funds` → `int_benchmark_map`)
| Index | Benchmark fund (rank 1) | Direct from | Used for |
|---|---|---|---|
| Nifty 50 | UTI Nifty 50 Index Fund | Jan 2013 (regular 2006) | Large Cap |
| Nifty Midcap 150 | Motilal Oswal Nifty Midcap 150 Index | Sep 2019 | Mid Cap |
| Nifty Smallcap 250 | Motilal Oswal Nifty Smallcap 250 Index | Sep 2019 | Small Cap |
| Nifty 500 | Motilal Oswal Nifty 500 Index | Sep 2019 | Flexi, Focused, Value, Contra, Dividend Yield, ELSS, other themes |
| Nifty LargeMidcap 250 | Edelweiss Nifty Large Midcap 250 Index | Dec 2021 | Large & Mid Cap |
| Nifty 500 Multicap 50:25:25 | HDFC Nifty500 Multicap 50:25:25 Index | Aug 2024 | Multi Cap |
| Sector indices | Financial Services, IT, Pharma, Consumption, Infrastructure, Auto | 2022–2024 | Sectoral/Thematic by name |

- **Basis:** category 2,218 · sector theme 560 · Nifty 500 fallback 620 · not covered 858 (779 legacy funds of unknown size, 79 international funds).
- **The big caveat for Finding 1:** outside Large Cap, index funds only exist from 2019, so long "beat the benchmark" windows are possible for Large Cap only (open question for P7).

## Categories and closures (`int_scheme_enriched`)
- Legacy "Growth" funds: 599 of 1,381 inferred from name words — Sectoral/Thematic 164, Value 115 (mostly closed-ended "Value Fund Series"), Large Cap 95, Small Cap 90, Focused 54, Mid Cap 33, others 48. The rest (closed-ended series, "Opportunities", "Equity Fund") stay unknown.
- Closure types: matured 23,558 · live 8,803 · merged or wound up 4,699 · no NAV 572 · share class closed 538 · segregated portfolio 260.

## [RL] Proxy assets (`int_proxy_assets`)
2,121 schemes in 16 groups: gold 131, silver 79, gilt 507, 10-year gilt 65, US 68, global 244, and sectors — banking & financial 244, consumption 167, infrastructure 141, healthcare 114, IT 113, energy 71, auto 59, realty 51, metal 35, PSU 32. Representatives with history from 2006–07 for most groups (gold: UTI Gold ETF, Apr 2007); silver only from Jan 2022 and metal from Oct 2019.

---

# Data profile — returns (P6)

*First build of `models/marts/returns/`, 18 Dec 2026: 6 models + 1 audit table, 21 new data tests (129 in all), all passing. ~35 s extra build time on top of P5 (fact_return_daily ~30 s). A fresh warehouse is now ~1.25 GB (DuckDB files grow with rebuilds; delete and rebuild to compact).*

## Row counts
| Model | Rows | Share classes |
|---|---|---|
| fact_return_daily | 16,476,278 | 17,455 (growth 15,911 + unknown option 1,544) |
| fact_nav_monthly | 808,157 | 17,455 |
| mart_rolling_returns | 1,295,409 | 13,211 — 12 m: 606,823 · 36 m: 351,433 · 60 m: 238,509 · 120 m: 98,644 |
| fact_sip_cashflows → mart_sip_returns | 908,967 → 27,543 | 13,734 |

Windows run from Apr 2006 starts to Nov 2026 ends (data ends 16 Dec 2026, so December has no fresh month-end price yet). 1,299 live share classes have at least one full 10-year window.

## Screening (`fact_return_daily.anomaly`, list in `audit.qa_return_anomalies`)
| Anomaly | Steps | Classes | Treatment | Typical case |
|---|---|---|---|---|
| rebase | 261 | 256 | power of ten removed, rest kept | liquid funds 16 → 1,600 (face value 10 → 1,000, 2011-14); ETF 1:10 splits (Nifty Bank BeES Dec 2019, gold ETFs 2020-26) |
| bad_nav | 24 | 21 | NAV dropped | Quant Small Cap 25 → 73 → 25 (Jan 2008); ICICI funds on 2 Jan 2008 |
| equity_outlier | 27 | 22 | step set to 0 | UTI Large & Mid Cap −50 % on 5 Jun 2009; Reliance institutional plans reset to 10.0000 on 1 Apr 2010; two ETFs' 1:5 split on 16 Aug 2022 |
| after_gap | 31 | 29 | label only | a move above 20 % after more than 30 days without a NAV |

- **312 of 16,458,823 steps fixed (0.002 %).** 355 moves above 20 % are kept as real, plus the 31 after gaps: the 15-20 May 2009 election rally, the 23 Mar 2020 crash (bank funds −17 %), credit events and segregated-portfolio recoveries (+126 % to +294 %), overseas funds, and the silver ETF's −20 % on Budget Sunday, 1 Feb 2026.
- **How the rules were found.** A first pass flagged 87 outliers; reading them showed three faults, each fixed: overseas FoFs and side pockets were judged against the Indian market; a 7-day step was compared with a 1-day market move (flagging the 2009 rally); arbitrage funds that *didn't* move on 18 May 2009 were flagged. Sector funds and ETFs get a 40 % allowance (PSU banks +27 % on 25 Oct 2017 is real).

## Return basis (`dim_return_basis`)
| Basis | Classes | Meaning |
|---|---|---|
| growth | 15,911 | growth option |
| growth_like | 313 | unknown option, keeps pace with a growth sibling |
| assumed_growth | 1,110 | unknown option, no sibling to check (mostly ETFs, FMPs) |
| payout_suspected | 121 | unknown option, trails its growth sibling by over 2.5 %/yr — kept out of findings |

**99.3 %** of growth-like classes count as total return. Calibration of the sibling test (over ≥ 1 year of overlap): IDCW classes trail their growth sibling by a median 5.1 %/yr (62 % by over 2.5 %); growth classes by over 2.5 %/yr in only 0.5 % of cases.

## Checks against the Python reference and against known numbers
- 200 random classes with 3+ years of history: **18,247** rolling windows (12 and 36 months) — the same windows, CAGR equal to 4e-16; **485** SIPs — units, value and XIRR equal to 1e-15.
- Sense check (direct growth, 10 years to Nov 2026): UTI Nifty 50 Index 13.3 %/yr, HDFC Mid Cap 17.9 %, Nippon India Small Cap 20.9 %, Parag Parikh Flexi Cap 18.1 %; SBI Liquid 6.1-6.9 % in every window.
- Median trailing SIP XIRR over all classes: 7.3 % (1 year), 7.2 % (3), 8.1 % (5), 8.8 % (10) — debt funds are most of the classes.

## P5 review list closed: twins where direct trails regular
Of the 146 NAV-confirmed pairs flagged `direct_lags_regular`, **138 are IDCW pairs** — payouts in the first 400 days, as suspected; findings don't use IDCW classes. Of the **8 growth pairs**, 2 resolve over the full shared life on the screened index (Quant Focused, Tata Silver ETF FoF: direct ahead by 0.9 %/yr and 0.02 %/yr). **6 still show direct trailing** (ABSL Government Securities −27 %/yr to 2015, HDFC Quarterly Interval −18 %, LIC Floater MIP −6 %, JM Liquid −5.5 %, Kotak Aggressive Hybrid −2.7 %, Tata Fixed Income Portfolio −0.7 %): a wrong pair or a payout class labelled growth. P7 excludes them from Finding 2.
