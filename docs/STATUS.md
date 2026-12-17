# Status

*Last updated: 17 Dec 2026*

## Done
- Stage 1: idea chosen — FundScope first, then NyayaLens
- Stage 2: workflow, stack and milestones set (see BRIEF.md)
- Scope agreed for both projects (see SCOPE.md here and in NyayaLens)
- **P1 code (17 Dec):** `environment.yml`, `pyproject.toml`, `src/fundscope` package (CLI, config, stage stubs), 8 tests, CI workflow, MIT licence. Tested on a clean install: tests, lint and format all pass.

## Waiting on Aryan (to close P1)
1. Create the venv (README quick start) and check `fundscope --help`, `fundscope info`, `pytest -q`
2. Set the repo's git identity to aryan.dtucsda@gmail.com, first commit, publish to GitHub under aryandtucsda-creator (public repo `FundScope`)
3. Check the Actions tab: CI run is green

## Next
- **P2 — NAV archive ingest** (BLUEPRINT.md §9). New chat: "Continue FundScope — P2"

## Blockers
- None

## Notes
- An empty `data/` folder exists in the project (git-ignored, harmless).
