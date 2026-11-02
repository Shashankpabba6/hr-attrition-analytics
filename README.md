# HR Attrition & Pay Equity Analytics

A people-analytics readout for a simulated ~2,300-person tech company (HRIS extract, 2021–2026). It answers
the questions an HR business partner actually gets asked: *who is leaving, when, why, which managers have a
problem, and do we pay fairly?* It uses methods that hold up to scrutiny: survival analysis, odds ratios with
cluster-bootstrapped CIs, funnel plots, and regression-adjusted pay gaps.

**Full readout: [reports/insights.md](reports/insights.md)**

## Findings

| question | answer |
|---|---|
| How bad is attrition? | **12.0%** voluntary over the last 12 months (266 people), roughly **₹33 crore/yr** in replacement cost |
| When do people leave? | **Two risk windows:** 12–24 months (**11%** annualised, vs 5% in the first 6 months) and **5+ years** (11%) |
| Why the 5-year spike? | **Stalled growth, not pay:** 53% of 5+ year employees haven't been promoted in 3 years (vs 16% of others), while below-band pay is about the same (14% vs 12%) |
| What predicts leaving? | low engagement (**OR 2.15**), pay below 0.9 of band (**1.87**), sales/CS (1.32), no promotion in 3 years (1.25). Remote work is protective (**0.70**) |
| Manager hotspots? | **2 managers** above the 99.8% control limit for their team size |
| Gender pay gap | raw **−16.0%** → adjusted **−1.5%** (95% CI −2.4% to −0.7%). Most of the raw gap is *representation* (women: 34% of L1, 15% of L6), but a real ~1.5% gap remains |
| Open question | women leave somewhat more (OR 1.19) even after controls, and pay explains only a little of it |

![survival](reports/figures/survival.png)
![drivers](reports/figures/drivers.png)

## Methods (and the mistakes they avoid)

| analysis | method | the naive version, and why it's wrong |
|---|---|---|
| Attrition by segment | exits ÷ **person-years of exposure** | exits ÷ current headcount flatters fast-growing teams |
| Attrition by tenure | **Kaplan–Meier** with Greenwood CIs, exposure-split hazard by band, **log-rank** test across functions | grouping leavers by "tenure at exit" reported **69%** first-year attrition, because long-stayers' years all land in the last band |
| Drivers | logistic regression on **point-in-time annual snapshots** (`ASOF JOIN`s in DuckDB, so features are as of 1 April and the outcome is exits in the next 12 months), **cluster bootstrap by employee** for CIs | using today's attributes to explain past exits leaks the future (e.g. engagement after a resignation) |
| Managers | **funnel plot** with binomial control limits | ranking raw team attrition just surfaces small teams with bad luck |
| Pay equity | OLS on log salary, **HC1 robust SEs**, raw vs adjusted | quoting only the raw gap conflates *pay discrimination* with *representation*. They need different fixes |

All the statistics (KM, log-rank, robust OLS, funnel limits) are implemented in `hr/stats.py` with numpy/scipy,
and tested against textbook cases.

![funnel](reports/figures/manager_funnel.png)
![pay](reports/figures/pay_equity.png)

## SQL

| file | what it does |
|---|---|
| `01_headcount_attrition.sql` | month-end headcount from hire/exit spells, plus trailing-12-month attrition via window frames |
| `02_attrition_by_segment.sql` | exposure-based annual rates for any dimension (templated `{dim}` / `{expr}`) |
| `03_exit_reasons.sql` | stated exit reasons with median tenure |
| `04_current_pay.sql` | current job per active employee (`arg_max` over job history) |
| `05_snapshots.sql` | point-in-time feature table: `ASOF JOIN` for job / engagement / rating, `lag()` for promotion and manager changes, band-midpoint compa-ratio |

## Running it

```bash
make report   # docker: simulate -> SQL -> analysis -> reports/insights.md + figures + summary.json
make test
```

Locally: `pip install -r requirements.txt && python -m hr.analysis`.

## Tests

- **stats:** KM matches a hand-computed example, log-rank detects real differences but not noise, robust OLS
  recovers coefficients under heteroskedastic noise, funnel limits narrow with n
- **SQL:** headcount flow balances every month (Δheadcount = hires − exits), snapshots contain nobody who had
  already left and no duplicates, segment rates are plausible
