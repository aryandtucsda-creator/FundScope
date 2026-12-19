# Analysis notebooks

One notebook per finding. Each reads the warehouse built by `fundscope build` (read-only,
through `fundscope.analysis`), shows the numbers behind the finding, draws its charts in
the house style (light, serif, green heatmaps) and saves them to `figures/`.

| Notebook | Finding | Marts it reads |
|---|---|---|
| `01_active_vs_passive.ipynb` | F1: share of active equity funds beating their category's index fund, survivorship-corrected | `findings.mart_active_vs_passive`, `fact_active_vs_passive` |
| `02_regular_plan_cost.ipynb` | F2: what a Rs 10,000 monthly SIP loses in the regular plan | `findings.mart_regular_cost_by_category`, `mart_regular_cost`, `dim_regular_cost_pair` |
| `02b_ter_vs_returns.ipynb` | Does a higher expense ratio buy better returns? | `findings.mart_ter_vs_returns` |

P8 adds skill vs luck and persistence (F3, F4), P9 the behaviour gap (F5).

## Running them
```bat
pip install -e ".[dev,dbt,analysis]"
fundscope build
```
Then open a notebook in VS Code, pick the `.venv` kernel and *Run All*. The notebooks are
committed with their outputs, so the charts also show on GitHub. Close the notebook (or
restart its kernel) before the next `fundscope build`: it holds the warehouse open.

*Analysis, not investment advice.*
