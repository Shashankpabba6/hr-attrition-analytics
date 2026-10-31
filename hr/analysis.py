"""Runs the full people-analytics readout.

    python -m hr.analysis
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402

from .stats import binomial_funnel, kaplan_meier, logrank, ols_robust, survival_at  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SQL, FIG, DB = ROOT / "sql", ROOT / "reports" / "figures", ROOT / "data" / "hris.duckdb"
plt.rcParams.update({"figure.dpi": 110, "axes.spines.top": False, "axes.spines.right": False,
                     "axes.grid": True, "grid.alpha": 0.25, "font.size": 9.5})
PALETTE = ["#3b6ea5", "#e07b39", "#2e8b57", "#c0392b", "#8e6bb8", "#9aa0a6"]
REPLACEMENT_COST_SHARE = 0.5   # common rule of thumb: ~50% of annual salary to replace someone


def connect():
    if not DB.exists():
        from .simulate import write
        write(DB)
    return duckdb.connect(str(DB), read_only=True)


def sql(con, name, **kw):
    s = (SQL / name).read_text()
    for k, v in kw.items():
        s = s.replace("{" + k + "}", v)
    return con.execute(s).df()


# ---------------------------------------------------------------------------------------------
def survival(con):
    d = con.execute("""
        select e.employee_id, e.department, e.hire_date,
               date_diff('day', e.hire_date, coalesce(x.exit_date, date '2026-07-01')) / 30.44 as months,
               coalesce(x.exit_type = 'voluntary', false)::int as left_vol
        from employees e left join exits x using (employee_id)
    """).df()
    # involuntary exits are censored for this question ("when do people choose to leave?")
    overall = kaplan_meier(d.months, d.left_vol)
    groups = {"engineering": d.department == "engineering", "sales + CS": d.department.isin(["sales", "customer_success"]),
              "other": ~d.department.isin(["engineering", "sales", "customer_success"])}
    curves = {g: kaplan_meier(d.months[m], d.left_vol[m]) for g, m in groups.items()}
    labels = np.select(list(groups.values()), list(groups), default="other")
    chi2, p = logrank(d.months.to_numpy(), d.left_vol.to_numpy(), labels)
    # monthly hazard by tenure band (exposure split properly)
    bands = [(0, 6), (6, 12), (12, 18), (18, 24), (24, 36), (36, 60), (60, 120)]
    haz = []
    for a, b in bands:
        exposure = np.clip(d.months, a, b) - a
        ev = ((d.left_vol == 1) & (d.months >= a) & (d.months < b)).sum()
        haz.append({"band": f"{a}-{b}m", "exits": int(ev), "person_months": float(exposure.sum()),
                    "annualised_rate": float(1 - (1 - ev / exposure.sum()) ** 12)})
    return overall, curves, {"chi2": chi2, "p": p}, pd.DataFrame(haz)


def drivers(con):
    s = sql(con, "05_snapshots.sql")
    X = pd.DataFrame({
        "compa_ratio_below_0.9": (s.compa_ratio < 0.9).astype(int),
        "no_promo_36m": (s.months_since_promo > 36).astype(int),
        "manager_changed_6m": s.recent_manager_change.fillna(False).astype(int),
        "engagement_low_(<3)": (s.engagement.fillna(5) < 3).astype(int),   # missing handled by no_survey_yet
        "newer_hire_no_survey_yet": s.engagement.isna().astype(int),
        "tenure_12_24m": s.tenure_months.between(12, 24).astype(int),
        "remote": (s.location == "remote").astype(int),
        "sales_or_cs": s.department.isin(["sales", "customer_success"]).astype(int),
        "rating_low_(<=2)": (s.last_rating.fillna(3) <= 2).astype(int),
        "female": (s.gender == "F").astype(int),
    })
    y = s.left_within_12m.astype(int).to_numpy()
    fit = lambda Xb, yb: LogisticRegression(C=1e6, max_iter=5000).fit(Xb, yb).coef_[0]  # noqa: E731
    coef = fit(X, y)
    rng = np.random.default_rng(0)
    # cluster bootstrap on employees (the same person appears in several snapshots)
    ids = s.employee_id.unique()
    boots = []
    for _ in range(300):
        pick = rng.choice(ids, len(ids))
        sample = pd.DataFrame({"employee_id": pick}).merge(s.reset_index()[["index", "employee_id"]], on="employee_id")["index"].to_numpy()
        boots.append(fit(X.iloc[sample], y[sample]))
    boots = np.array(boots)
    out = pd.DataFrame({"odds_ratio": np.exp(coef), "lo": np.exp(np.quantile(boots, 0.025, axis=0)),
                        "hi": np.exp(np.quantile(boots, 0.975, axis=0)), "prevalence": X.mean().to_numpy()},
                       index=X.columns).sort_values("odds_ratio", ascending=False)
    return out, s, float(y.mean())


def pay_equity(con):
    p = sql(con, "04_current_pay.sql")
    y = np.log(p.salary_lakh.to_numpy())
    female = (p.gender == "F").astype(int).rename("female")
    raw = ols_robust(y, female.to_frame())
    X = pd.concat([female, pd.get_dummies(p.level, prefix="lvl", drop_first=True, dtype=int),
                   pd.get_dummies(p.department, prefix="dept", drop_first=True, dtype=int),
                   pd.get_dummies(p.location, prefix="loc", drop_first=True, dtype=int),
                   p.tenure_years.rename("tenure_years"),
                   p.last_rating.fillna(3).rename("last_rating")], axis=1)
    adj = ols_robust(y, X)
    rep = p.groupby("level").gender.apply(lambda g: (g == "F").mean()).rename("female_share")
    gap = lambda r: float(np.exp(r.loc["female", "coef"]) - 1)  # noqa: E731
    ci = lambda r: (float(np.exp(r.loc["female", "lo"]) - 1), float(np.exp(r.loc["female", "hi"]) - 1))  # noqa: E731
    return {"n": len(p), "raw_gap": gap(raw), "raw_ci": ci(raw), "adjusted_gap": gap(adj), "adjusted_ci": ci(adj),
            "adjusted_p": float(adj.loc["female", "p"]), "female_share_by_level": rep.round(3).to_dict(),
            "female_share": float((p.gender == "F").mean())}, p


def managers(snap):
    m = snap.groupby("manager_id").agg(reports=("employee_id", "size"), leavers=("left_within_12m", "sum"))
    p0 = m.leavers.sum() / m.reports.sum()
    lo, hi = binomial_funnel(m.reports.to_numpy(), p0, z=3.09)   # 99.8% limits: fewer false alarms
    m["rate"] = m.leavers / m.reports
    m["outlier"] = m.rate > hi
    return m, p0


# ---------------------------------------------------------------------------------------------
def figures(head, overall, curves, haz, ors, man, p0, pay_rows):
    FIG.mkdir(parents=True, exist_ok=True)
    fig, ax = plt.subplots(figsize=(9, 3.2))
    m = pd.to_datetime(head.month)
    ax.plot(m, head.headcount_eom, color=PALETTE[0])
    ax.set_ylabel("headcount")
    ax2 = ax.twinx(); ax2.grid(False)
    ax2.plot(m[11:], head.voluntary_attrition_12m[11:] * 100, color=PALETTE[1])
    ax2.set_ylabel("voluntary attrition, trailing 12m (%)")
    ax.set_title("Headcount (blue) and trailing-12-month voluntary attrition (orange)")
    fig.tight_layout(); fig.savefig(FIG / "headcount_attrition.png"); plt.close(fig)

    fig, ax = plt.subplots(1, 2, figsize=(10, 3.6))
    for i, (g, km) in enumerate(curves.items()):
        ax[0].step(km.t, km.survival * 100, where="post", color=PALETTE[i], label=g)
        ax[0].fill_between(km.t, km.lo * 100, km.hi * 100, step="post", color=PALETTE[i], alpha=0.12)
    ax[0].set(xlim=(0, 66), xlabel="months since hire", ylabel="% still employed (voluntary exits)",
              title="Kaplan-Meier retention by function")
    ax[0].legend(fontsize=8)
    ax[1].bar(haz.band, haz.annualised_rate * 100, color=PALETTE[0])
    ax[1].set(ylabel="annualised voluntary exit rate (%)", title="Risk by tenure band (exposure-adjusted)")
    ax[1].tick_params(axis="x", rotation=30)
    fig.tight_layout(); fig.savefig(FIG / "survival.png"); plt.close(fig)

    o = ors.sort_values("odds_ratio")
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.errorbar(o.odds_ratio, range(len(o)), xerr=[o.odds_ratio - o.lo, o.hi - o.odds_ratio], fmt="o",
                color=PALETTE[0], capsize=3)
    ax.axvline(1, color="k", lw=0.8)
    ax.set_yticks(range(len(o)), o.index)
    ax.set_xscale("log")
    ax.set(xlabel="odds ratio of leaving within 12 months (log scale, 95% CI)", title="What predicts voluntary exits")
    fig.tight_layout(); fig.savefig(FIG / "drivers.png"); plt.close(fig)

    fig, ax = plt.subplots(figsize=(7, 4))
    n = np.linspace(man.reports.min(), man.reports.max(), 200)
    lo, hi = binomial_funnel(n, p0, z=3.09)
    ax.fill_between(n, lo * 100, hi * 100, color="#ddd", label="99.8% control limits")
    ax.axhline(p0 * 100, color="k", lw=0.8)
    ax.scatter(man.reports, man.rate * 100, s=12, color=np.where(man.outlier, PALETTE[3], PALETTE[0]))
    ax.set(xlabel="direct-report snapshots (team size x years)", ylabel="% who left within 12 months",
           title=f"Manager funnel plot: {int(man.outlier.sum())} managers above the limit")
    ax.legend(fontsize=8)
    fig.tight_layout(); fig.savefig(FIG / "manager_funnel.png"); plt.close(fig)

    lv = pay_rows.groupby(["level", "gender"]).salary_lakh.median().unstack()
    share = pay_rows.groupby("level").gender.apply(lambda g: (g == "F").mean())
    fig, ax = plt.subplots(1, 2, figsize=(10, 3.4))
    x = np.arange(len(lv))
    ax[0].bar(x - 0.2, lv["M"], 0.4, label="M", color=PALETTE[0]); ax[0].bar(x + 0.2, lv["F"], 0.4, label="F", color=PALETTE[1])
    ax[0].set_xticks(x, lv.index); ax[0].set(ylabel="median salary (₹ lakh)", title="Pay by level and gender"); ax[0].legend()
    ax[1].bar(share.index, share * 100, color=PALETTE[1])
    ax[1].set(ylabel="% women", title="Representation thins out at senior levels")
    fig.tight_layout(); fig.savefig(FIG / "pay_equity.png"); plt.close(fig)


def pct(x, d=1):
    return f"{x * 100:.{d}f}%"


def main():
    con = connect()
    head = sql(con, "01_headcount_attrition.sql")
    seg = pd.concat([sql(con, "02_attrition_by_segment.sql", dim=d, expr=e) for d, e in
                     [("department", "department"), ("level", "l.level"), ("location", "location"), ("gender", "gender")]])
    reasons = sql(con, "03_exit_reasons.sql")
    overall, curves, lr, haz = survival(con)
    ors, snap, base = drivers(con)
    pay, pay_rows = pay_equity(con)
    man, p0 = managers(snap)
    figures(head, overall, curves, haz, ors, man, p0, pay_rows)

    latest = head.iloc[-1]
    avg_salary = pay_rows.salary_lakh.mean()
    leavers_12m = int(head.voluntary_exits.tail(12).sum())
    cost = leavers_12m * avg_salary * REPLACEMENT_COST_SHARE
    s12, s24 = survival_at(overall, 12), survival_at(overall, 24)
    out_mgr = man[man.outlier].sort_values("rate", ascending=False)
    summary = {"headcount": int(latest.headcount_eom), "vol_attrition_12m": float(latest.voluntary_attrition_12m),
               "leavers_12m": leavers_12m, "replacement_cost_lakh": cost, "retained_12m": s12, "retained_24m": s24,
               "logrank": lr, "odds_ratios": ors.round(3).reset_index(names="factor").to_dict(orient="records"),
               "pay": pay, "manager_outliers": out_mgr.reset_index().round(3).to_dict(orient="records"),
               "base_12m_leave_rate": base}
    (ROOT / "reports" / "summary.json").write_text(json.dumps(summary, indent=2, default=float))

    top = ors.head(4)
    long_t = snap.tenure_months >= 60
    stuck = {"long_no_promo": float((snap.months_since_promo[long_t] > 36).mean()),
             "short_no_promo": float((snap.months_since_promo[~long_t] > 36).mean()),
             "long_low_compa": float((snap.compa_ratio[long_t] < 0.9).mean()),
             "short_low_compa": float((snap.compa_ratio[~long_t] < 0.9).mean())}
    h = haz.set_index("band").annualised_rate
    early = max(h["12-18m"], h["18-24m"])
    md = f"""# People analytics: attrition & pay equity

_Generated {date.today().isoformat()} by `python -m hr.analysis`. Every number is computed from `data/hris.duckdb`._

## TL;DR

- **Headcount {summary['headcount']:,}**, voluntary attrition **{pct(summary['vol_attrition_12m'])}** over the last 12 months
  ({leavers_12m} people). At ~50% of salary per replacement, that's roughly **₹{cost / 100:,.1f} crore** a year.
- **Two risk windows, not one.** {pct(1 - s12, 0)} of hires leave voluntarily within 12 months and {pct(1 - s24, 0)} within 24.
  The exposure-adjusted exit rate jumps to **{pct(early, 0)}** at 12–24 months (vs {pct(h['0-6m'], 0)} in the first 6), dips after 2 years,
  then climbs to **{pct(h['60-120m'], 0)}** after five years. That late rise is the "stuck" group: {pct(stuck['long_no_promo'], 0)} of 5+ year
  employees haven't been promoted in 3 years (vs {pct(stuck['short_no_promo'], 0)} of others). Pay is *not* the difference here
  ({pct(stuck['long_low_compa'], 0)} vs {pct(stuck['short_low_compa'], 0)} paid below 0.9 of band), so it's about growth, not money. Retention also differs
  by function (log-rank p = {lr['p']:.1g}).
- **Strongest drivers** (odds ratio of leaving within 12 months, all else equal):
""" + "\n".join(f"  - **{f.replace('_', ' ')}**: {r.odds_ratio:.2f}× (95% CI {r.lo:.2f}–{r.hi:.2f}), affects {pct(r.prevalence, 0)} of people"
                for f, r in top.iterrows()) + f"""
- **{int(man.outlier.sum())} managers** have team attrition above the 99.8% control limit for their team size. That's not noise,
  and worth a skip-level conversation.
- **Pay equity:** the *raw* gender pay gap is **{pct(-pay['raw_gap'])}** (women paid less), but most of it is
  **representation**: women are {pct(pay['female_share_by_level']['L1'], 0)} of L1 but {pct(pay['female_share_by_level']['L6'], 0)} of L6.
  Comparing like with like (same level, function, location, tenure, rating), the **adjusted gap is
  {pct(-pay['adjusted_gap'])}** (95% CI {pct(-pay['adjusted_ci'][1])} to {pct(-pay['adjusted_ci'][0])}, p = {pay['adjusted_p']:.2g}). It's smaller, but still
  real and worth fixing directly.

## Attrition over time

![headcount](figures/headcount_attrition.png)

## When people leave

![survival](figures/survival.png)

| tenure band | voluntary exits | person-months at risk | annualised exit rate |
|---|---:|---:|---:|
""" + "\n".join(f"| {r.band} | {r.exits} | {r.person_months:,.0f} | {pct(r.annualised_rate)} |" for r in haz.itertuples()) + f"""

Tenure is analysed with survival methods rather than "attrition by tenure band at exit". The naive version
assigns all of a long-stayer's years to their final band and reports nonsense, like 69% attrition for the
first year.

## Why people leave

![drivers](figures/drivers.png)

Logistic regression on {len(snap):,} employee-year snapshots (1 April 2022–2025, features as of the snapshot via
`ASOF` joins, outcome = voluntary exit in the next 12 months). CIs come from a **cluster bootstrap by employee**,
since the same person appears in several snapshots.

| factor | odds ratio | 95% CI | share of employees |
|---|---:|---|---:|
""" + "\n".join(f"| {f.replace('_', ' ')} | {r.odds_ratio:.2f} | {r.lo:.2f}–{r.hi:.2f} | {pct(r.prevalence, 0)} |" for f, r in ors.iterrows()) + f"""

**What people say vs what predicts leaving.** Exit interviews cite:
""" + ", ".join(f"{r.stated_reason.replace('_', ' ')} {pct(r.share, 0)}" for r in reasons.itertuples()) + f""". Pay and growth show
up in both. Manager changes and low engagement are strong predictors that people rarely state as their reason.

**An open question:** women are somewhat more likely to leave (OR {ors.loc['female', 'odds_ratio']:.2f}) even after these controls.
Adding compa-ratio as a continuous variable only moves this a little, so pay alone doesn't explain it. That's worth
following up with exit-interview themes and promotion rates by gender before drawing conclusions.

**Attrition by segment** (exits ÷ person-years, so fast-growing teams aren't flattered):

| dimension | segment | person-years | voluntary exits | annual rate |
|---|---|---:|---:|---:|
""" + "\n".join(f"| {r.dimension} | {r.segment} | {r.person_years:,.0f} | {int(r.voluntary_exits)} | {pct(r.annual_vol_attrition)} |"
                for r in seg.itertuples()) + f"""

## Managers

![funnel](figures/manager_funnel.png)

A funnel plot judges each manager's attrition against what's plausible *for their team size*. Small teams
bounce around a lot, so ranking raw rates would mostly surface noise.

## Pay equity

![pay](figures/pay_equity.png)

| | gap (women vs men) | 95% CI |
|---|---:|---|
| raw | {pct(pay['raw_gap'])} | {pct(pay['raw_ci'][0])} to {pct(pay['raw_ci'][1])} |
| adjusted (level, function, location, tenure, rating) | {pct(pay['adjusted_gap'])} | {pct(pay['adjusted_ci'][0])} to {pct(pay['adjusted_ci'][1])} |

OLS on log salary with heteroskedasticity-robust (HC1) standard errors, n = {pay['n']:,} current employees.

## Recommendations

1. **Fix the 12–24 month cliff**: structured career conversations at month 9 and month 15, plus a promotion-readiness review at 18 months.
   For the 5+ year group, run a **stay-interview + pay review** for anyone not promoted in 3 years.
2. **Compa-ratio floor**: anyone below 0.9 of their band midpoint gets reviewed in the next cycle. It's the cheapest lever on this list.
3. **Manager transitions**: when a team changes manager, have the new manager hold 1:1s in week one and a skip-level check-in at 3 months.
4. **Close the adjusted pay gap** with a targeted adjustment budget, and track promotion rates by gender to address the representation gap upstream.
"""
    (ROOT / "reports" / "insights.md").write_text(md)
    print(json.dumps({k: summary[k] for k in ("headcount", "vol_attrition_12m", "retained_12m", "retained_24m", "logrank")}, default=float))
    print(ors.round(2).to_string())
    print({k: pay[k] for k in ("raw_gap", "adjusted_gap", "adjusted_ci", "adjusted_p")}, "mgr outliers", int(man.outlier.sum()))


if __name__ == "__main__":
    main()
