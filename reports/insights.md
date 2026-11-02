# People analytics: attrition & pay equity

_Generated 2026-11-02 by `python -m hr.analysis`. Every number is computed from `data/hris.duckdb`._

## TL;DR

- **Headcount 2,302**, voluntary attrition **12.0%** over the last 12 months
  (266 people). At ~50% of salary per replacement, that's roughly **₹33.1 crore** a year.
- **Two risk windows, not one.** 6% of hires leave voluntarily within 12 months and 16% within 24.
  The exposure-adjusted exit rate jumps to **11%** at 12–24 months (vs 5% in the first 6), dips after 2 years,
  then climbs to **11%** after five years. That late rise is the "stuck" group: 53% of 5+ year
  employees haven't been promoted in 3 years (vs 16% of others). Pay is *not* the difference here
  (14% vs 12% paid below 0.9 of band), so it's about growth, not money. Retention also differs
  by function (log-rank p = 0.0002).
- **Strongest drivers** (odds ratio of leaving within 12 months, all else equal):
  - **engagement low (<3)**: 2.15× (95% CI 1.76–2.62), affects 11% of people
  - **compa ratio below 0.9**: 1.87× (95% CI 1.57–2.26), affects 12% of people
  - **newer hire no survey yet**: 1.69× (95% CI 1.41–2.01), affects 29% of people
  - **sales or cs**: 1.32× (95% CI 1.14–1.52), affects 26% of people
- **2 managers** have team attrition above the 99.8% control limit for their team size. That's not noise,
  and worth a skip-level conversation.
- **Pay equity:** the *raw* gender pay gap is **16.0%** (women paid less), but most of it is
  **representation**: women are 34% of L1 but 15% of L6.
  Comparing like with like (same level, function, location, tenure, rating), the **adjusted gap is
  1.5%** (95% CI 0.7% to 2.4%, p = 0.00045). It's smaller, but still
  real and worth fixing directly.

## Attrition over time

![headcount](figures/headcount_attrition.png)

## When people leave

![survival](figures/survival.png)

| tenure band | voluntary exits | person-months at risk | annualised exit rate |
|---|---:|---:|---:|
| 0-6m | 85 | 21,907 | 4.6% |
| 6-12m | 134 | 19,861 | 7.8% |
| 12-18m | 165 | 17,839 | 10.6% |
| 18-24m | 148 | 15,775 | 10.7% |
| 24-36m | 142 | 26,820 | 6.2% |
| 36-60m | 273 | 38,578 | 8.2% |
| 60-120m | 394 | 38,900 | 11.5% |

Tenure is analysed with survival methods rather than "attrition by tenure band at exit". The naive version
assigns all of a long-stayer's years to their final band and reports nonsense, like 69% attrition for the
first year.

## Why people leave

![drivers](figures/drivers.png)

Logistic regression on 7,749 employee-year snapshots (1 April 2022–2025, features as of the snapshot via
`ASOF` joins, outcome = voluntary exit in the next 12 months). CIs come from a **cluster bootstrap by employee**,
since the same person appears in several snapshots.

| factor | odds ratio | 95% CI | share of employees |
|---|---:|---|---:|
| engagement low (<3) | 2.15 | 1.76–2.62 | 11% |
| compa ratio below 0.9 | 1.87 | 1.57–2.26 | 12% |
| newer hire no survey yet | 1.69 | 1.41–2.01 | 29% |
| sales or cs | 1.32 | 1.14–1.52 | 26% |
| no promo 36m | 1.25 | 1.07–1.50 | 28% |
| manager changed 6m | 1.25 | 0.97–1.51 | 9% |
| tenure 12 24m | 1.22 | 1.00–1.44 | 18% |
| female | 1.19 | 1.03–1.38 | 27% |
| rating low (<=2) | 0.90 | 0.75–1.05 | 22% |
| remote | 0.70 | 0.54–0.90 | 10% |

**What people say vs what predicts leaving.** Exit interviews cite:
compensation 24%, career growth 22%, better offer 21%, manager 15%, personal 10%, relocation 8%. Pay and growth show
up in both. Manager changes and low engagement are strong predictors that people rarely state as their reason.

**An open question:** women are somewhat more likely to leave (OR 1.19) even after these controls.
Adding compa-ratio as a continuous variable only moves this a little, so pay alone doesn't explain it. That's worth
following up with exit-interview themes and promotion rates by gender before drawing conclusions.

**Attrition by segment** (exits ÷ person-years, so fast-growing teams aren't flattered):

| dimension | segment | person-years | voluntary exits | annual rate |
|---|---|---:|---:|---:|
| department | sales | 2,289 | 265 | 11.6% |
| department | customer_success | 1,747 | 163 | 9.3% |
| department | operations | 1,369 | 126 | 9.2% |
| department | product | 1,210 | 109 | 9.0% |
| department | engineering | 6,526 | 552 | 8.5% |
| department | finance | 580 | 49 | 8.5% |
| department | people | 446 | 36 | 8.1% |
| department | design | 943 | 59 | 6.2% |
| level | L1 | 1,766 | 243 | 13.8% |
| level | L2 | 3,915 | 389 | 9.9% |
| level | L3 | 4,099 | 390 | 9.5% |
| level | L4 | 2,814 | 198 | 7.0% |
| level | L5 | 1,516 | 94 | 6.2% |
| level | L6 | 1,001 | 45 | 4.5% |
| location | bengaluru | 8,238 | 763 | 9.3% |
| location | pune | 3,016 | 274 | 9.1% |
| location | gurugram | 2,382 | 213 | 8.9% |
| location | remote | 1,475 | 109 | 7.4% |
| gender | F | 4,102 | 405 | 9.9% |
| gender | M | 11,009 | 954 | 8.7% |

## Managers

![funnel](figures/manager_funnel.png)

A funnel plot judges each manager's attrition against what's plausible *for their team size*. Small teams
bounce around a lot, so ranking raw rates would mostly surface noise.

## Pay equity

![pay](figures/pay_equity.png)

| | gap (women vs men) | 95% CI |
|---|---:|---|
| raw | -16.0% | -20.5% to -11.3% |
| adjusted (level, function, location, tenure, rating) | -1.5% | -2.4% to -0.7% |

OLS on log salary with heteroskedasticity-robust (HC1) standard errors, n = 2,302 current employees.

## Recommendations

1. **Fix the 12–24 month cliff**: structured career conversations at month 9 and month 15, plus a promotion-readiness review at 18 months.
   For the 5+ year group, run a **stay-interview + pay review** for anyone not promoted in 3 years.
2. **Compa-ratio floor**: anyone below 0.9 of their band midpoint gets reviewed in the next cycle. It's the cheapest lever on this list.
3. **Manager transitions**: when a team changes manager, have the new manager hold 1:1s in week one and a skip-level check-in at 3 months.
4. **Close the adjusted pay gap** with a targeted adjustment budget, and track promotion rates by gender to address the representation gap upstream.
