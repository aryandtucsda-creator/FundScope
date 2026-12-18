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
