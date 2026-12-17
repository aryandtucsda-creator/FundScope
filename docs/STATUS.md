# Status

*Last updated: 17 Dec 2026*

## Done
- Stage 1: idea chosen — FundScope first, then NyayaLens
- Stage 2: workflow, stack and milestones set (see BRIEF.md)
- Scope agreed for both projects (see SCOPE.md here and in NyayaLens)
- **P1 — Environment + skeleton (done 17 Dec):** venv on Python 3.13, `src/fundscope` package with CLI + config, 8 tests passing, CI green on GitHub. First commit `251afdf` pushed to github.com/aryandtucsda-creator/FundScope.

- **P2 — NAV archive ingest (done 17 Dec):** `ingest/nav_archive.py` downloads the daily release, decompresses it, writes `schemes`/`securities`/`nav` Parquet, profiles them and skips when already up to date. 16 tests passing. Tested on the real release: 37.5 M NAV rows, 37,858 schemes, 2006-04-01 → 2026-12-16 (see DATA_PROFILE.md).

  Laptop run matched the test run exactly (download 12 s, NAV conversion ~2.5 min). Fixed on the way: SQLite connection now closed explicitly (Windows file lock), progress lines every 5 M rows.

- **P3 — Scheme metadata (done 17 Dec; laptop run matched the test run exactly):** every one of the 37,858 schemes with NAVs now has AMC and category; plan for all, option for 96%. Three new steps under `fundscope ingest`:
  - `amfi` — 440 of AMFI's raw daily reports (month-ends + gap-fill days) → per-day Parquet snapshots tagged with AMC and category heading. 1st run ~90 s, then only changed files.
  - `ter` — TER history from the tracker's git history: 45 monthly snapshots, Apr 2023 → Dec 2026, 81k rows.
  - `meta` — `data/interim/scheme_meta.parquet`, one row per scheme. Name parser scored against AMFI's own columns: plan 99.1 %, option 98.7 % right (7,400+ schemes).
  59 tests passing. Details and caveats in DATA_PROFILE.md (P3 section).
  Fixed on the way: deleting the 1.2 GB `funds.db` now retries when Windows reports it locked (WinError 32 on one laptop run), then warns instead of crashing.

## Waiting on Aryan
- Commit and push `P3: scheme metadata`; check CI is green

## Next
- **P4 — dbt warehouse** (BLUEPRINT.md §9): staging, dims, facts, tests. `category_map.csv` is already in `transform/seeds/`; `dim_scheme` is now one row per scheme (see DECISIONS, 17 Dec)

## Open questions carried forward
- 1,381 equity funds closed before 2018 only have AMFI's old "Growth" label (no large/mid/small). P5: infer sub-category from names (Bluechip, Top 100, Midcap…) or keep them out of category-level findings and say so.
- 1,594 schemes have no option in their name (mostly closed FMPs and ETFs; 397 are open-ended active funds). P6: treat a fund's only share class as growth-like, and detect IDCW payouts from NAV drops.
- TER is per fund (Regular and Direct columns), not per scheme code: P5 matches it by fund name (preview: 2,178 of 2,209 December names match exactly).
- TER history only starts April 2023, and SEBI changed what "Total TER" includes in April 2026 (average direct TER 0.46 % → 0.62 % overnight). Finding 4 must compare within one layout.

## Blockers
- None

## Notes
- An empty `data/` folder exists in the project (git-ignored, harmless).
- `securities.type`: 0 = growth / IDCW payout ISIN, 1 = IDCW reinvestment ISIN (from the archive README; P2 open question closed).
