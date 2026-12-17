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
