from pathlib import Path

import duckdb
import pytest

from hr import simulate

SQL = Path(__file__).resolve().parent.parent / "sql"


@pytest.fixture(scope="module")
def con():
    c = duckdb.connect()
    for name, df in simulate.simulate(seed=3).items():
        c.register("t", df)
        c.execute(f"create table {name} as select * from t")
        c.unregister("t")
    return c


def test_headcount_flow_balances(con):
    h = con.execute((SQL / "01_headcount_attrition.sql").read_text()).df()
    # headcount(t) = headcount(t-1) + hires(t) - exits(t), month by month
    d = h.headcount_eom.diff().iloc[1:]
    flow = (h.hires - h.voluntary_exits - h.involuntary_exits).iloc[1:]
    assert (d == flow).all()


def test_snapshots_point_in_time(con):
    s = con.execute((SQL / "05_snapshots.sql").read_text()).df()
    assert not s.duplicated(["snap", "employee_id"]).any()
    assert (s.tenure_months >= 0).all() and (s.months_since_promo <= s.tenure_months).all()
    # nobody in a snapshot had already left
    ex = con.execute("select employee_id, exit_date from exits").df()
    m = s.merge(ex, on="employee_id", how="left")
    assert not (m.exit_date < m.snap).any()


def test_segment_rates_use_exposure(con):
    q = (SQL / "02_attrition_by_segment.sql").read_text().replace("{dim}", "x").replace("{expr}", "'all'")
    r = con.execute(q).df().iloc[0]
    assert 0.03 < r.annual_vol_attrition < 0.3
