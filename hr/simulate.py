"""A 2,000-3,000 person tech company, Jan 2021 - Jun 2026 (HRIS-style extract).

Tables: employees, job_history (level/salary/manager changes), reviews (yearly rating),
engagement (yearly survey), exits.

Built-in effects (for the analysis to find, with noise):
* leaving risk peaks around 12-24 months of tenure
* pay below band midpoint (compa-ratio < 0.9) raises risk; so does no promotion in 3 years
* a manager change in the last 6 months raises risk; a few managers have much higher attrition
* low engagement raises risk; full-remote slightly lowers it
* women are under-represented at senior levels -> big *raw* pay gap, small *adjusted* gap
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
START, END = pd.Timestamp("2021-01-01"), pd.Timestamp("2026-07-01")
DEPTS = {"engineering": 0.42, "product": 0.08, "design": 0.05, "sales": 0.17, "customer_success": 0.12,
         "operations": 0.09, "finance": 0.04, "people": 0.03}
LEVELS = ["L1", "L2", "L3", "L4", "L5", "L6"]
BAND_MID = {"L1": 9.0, "L2": 14.0, "L3": 22.0, "L4": 34.0, "L5": 52.0, "L6": 80.0}   # ₹ lakh / yr
DEPT_PAY = {"engineering": 1.12, "product": 1.10, "design": 1.0, "sales": 0.95, "customer_success": 0.85,
            "operations": 0.85, "finance": 1.0, "people": 0.92}
LOCATIONS = {"bengaluru": 0.55, "pune": 0.2, "gurugram": 0.15, "remote": 0.10}


def simulate(seed: int = 12) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    months = pd.date_range(START, END, freq="MS")
    emps, jobs, exits, reviews, engage = [], [], [], [], []
    next_id = 1
    active: dict[int, dict] = {}
    n_mgr_pool = 140
    bad_managers = set(rng.choice(np.arange(1, n_mgr_pool + 1), 8, replace=False).tolist())

    def hire(t: pd.Timestamp, initial: bool = False):
        nonlocal next_id
        dept = rng.choice(list(DEPTS), p=list(DEPTS.values()))
        lvl_p = [0.22, 0.33, 0.25, 0.12, 0.06, 0.02]
        lvl = int(rng.choice(6, p=lvl_p))
        female = rng.random() < (0.36 - 0.05 * lvl)          # representation thins out at senior levels
        hire_date = t - pd.Timedelta(days=int(rng.integers(0, 6 * 365))) if initial else t + pd.Timedelta(days=int(rng.integers(0, 28)))
        compa = float(np.clip(rng.normal(1.0, 0.1), 0.7, 1.3))
        e = {"employee_id": next_id, "gender": "F" if female else "M", "department": dept,
             "location": rng.choice(list(LOCATIONS), p=list(LOCATIONS.values())),
             "hire_date": hire_date.normalize(), "birth_year": int(rng.integers(1972, 2003)),
             "level": lvl, "compa": compa - (0.025 if female else 0.0),   # small unexplained gap
             "manager_id": int(rng.integers(1, n_mgr_pool + 1)), "last_promo": hire_date, "last_mgr_change": hire_date,
             "engagement": float(np.clip(rng.normal(3.7, 0.6), 1, 5)), "perf": 3}
        active[next_id] = e
        emps.append({k: e[k] for k in ("employee_id", "gender", "department", "location", "hire_date", "birth_year")})
        jobs.append(_job(e, e["hire_date"]))
        next_id += 1

    def _job(e, t):
        sal = BAND_MID[LEVELS[e["level"]]] * DEPT_PAY[e["department"]] * e["compa"]
        return {"employee_id": e["employee_id"], "effective_date": t.normalize(), "level": LEVELS[e["level"]],
                "salary_lakh": round(sal, 2), "manager_id": e["manager_id"]}

    for _ in range(1500):
        hire(START, initial=True)

    for m in months[:-1]:
        # hiring: grow ~1.2%/month plus replace leavers
        for _ in range(int(rng.poisson(len(active) * 0.012 + 12))):
            hire(m)
        # yearly cycle in April: reviews, raises, promotions, engagement survey
        if m.month == 4:
            for e in active.values():
                if (m - e["hire_date"]).days < 180:
                    continue
                e["perf"] = int(np.clip(round(rng.normal(3.1 + 0.25 * (e["compa"] - 1), 0.85)), 1, 5))
                reviews.append({"employee_id": e["employee_id"], "cycle": m.year, "rating": e["perf"]})
                yrs = (m - e["last_promo"]).days / 365
                if e["level"] < 5 and e["perf"] >= 4 and yrs >= 1.5 and rng.random() < 0.55:
                    e["level"] += 1
                    e["compa"] = float(np.clip(rng.normal(0.95, 0.06), 0.75, 1.2))
                    e["last_promo"] = m
                else:
                    # merit raise doesn't keep up with the market for average performers -> compa drifts down
                    e["compa"] *= 1 + {1: -0.04, 2: -0.03, 3: -0.015, 4: 0.01, 5: 0.03}[e["perf"]]
                jobs.append(_job(e, m))
                e["engagement"] = float(np.clip(e["engagement"] + rng.normal(-0.05, 0.35), 1, 5))
                engage.append({"employee_id": e["employee_id"], "survey_year": m.year, "score": round(e["engagement"], 1)})
        # re-orgs: some people get a new manager
        for e in active.values():
            if rng.random() < 0.015:
                e["manager_id"] = int(rng.integers(1, n_mgr_pool + 1))
                e["last_mgr_change"] = m
                jobs.append(_job(e, m))

        # exits this month
        leaving = []
        for e in active.values():
            tenure_m = (m - e["hire_date"]).days / 30.4
            if tenure_m < 0:
                continue
            h = -5.15
            h += 0.9 * np.exp(-((tenure_m - 18) ** 2) / (2 * 8 ** 2))            # 12-24 month bump
            h += 1.6 * max(0, 0.9 - e["compa"]) * 5                               # underpaid
            h += 0.5 * ((m - e["last_promo"]).days > 3 * 365)                     # stuck
            h += 0.45 * ((m - e["last_mgr_change"]).days < 183 and e["last_mgr_change"] > e["hire_date"])
            h += 0.7 * (e["manager_id"] in bad_managers)
            h += 0.55 * (3.4 - e["engagement"])
            h -= 0.25 * (e["location"] == "remote")
            h += 0.25 * (e["department"] in ("sales", "customer_success"))
            p = 1 / (1 + np.exp(-h))
            if rng.random() < p:
                leaving.append((e, "voluntary"))
            elif e["perf"] <= 1 and rng.random() < 0.06:
                leaving.append((e, "involuntary"))
        for e, kind in leaving:
            reason = (rng.choice(["compensation", "career_growth", "manager", "relocation", "personal", "better_offer"],
                                 p=[0.24, 0.22, 0.14, 0.08, 0.12, 0.20]) if kind == "voluntary" else "performance")
            exits.append({"employee_id": e["employee_id"], "exit_date": m + pd.Timedelta(days=int(rng.integers(0, 28))),
                          "exit_type": kind, "stated_reason": reason})
            del active[e["employee_id"]]

    out = {
        "employees": pd.DataFrame(emps),
        "job_history": pd.DataFrame(jobs),
        "reviews": pd.DataFrame(reviews),
        "engagement": pd.DataFrame(engage),
        "exits": pd.DataFrame(exits),
        "managers": pd.DataFrame({"manager_id": np.arange(1, n_mgr_pool + 1)}),
    }
    return out


def write(db: Path = ROOT / "data" / "hris.duckdb") -> Path:
    import duckdb

    db.parent.mkdir(parents=True, exist_ok=True)
    db.unlink(missing_ok=True)
    con = duckdb.connect(str(db))
    for name, df in simulate().items():
        con.register("t", df)
        con.execute(f"create table {name} as select * from t")
        con.unregister("t")
        df.to_csv(db.parent / f"{name}.csv", index=False)
    con.close()
    return db


if __name__ == "__main__":
    import duckdb
    db = write()
    c = duckdb.connect(str(db), read_only=True)
    for t in ["employees", "job_history", "reviews", "engagement", "exits"]:
        print(f"{t:<12} {c.execute(f'select count(*) from {t}').fetchone()[0]:>8,}")
    print(c.execute("select exit_type, count(*) from exits group by 1").fetchall())
