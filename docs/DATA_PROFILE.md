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
- `securities.type` has values 0 (28,622 ISINs) and 1 (6,815). Probably growth/payout versus reinvestment ISINs — verify in P3.
- Not checked yet: large one-day jumps (mergers, NAV resets) — P4 data test.
- No category, plan or AMC information here: scheme names only. P3 adds those.
