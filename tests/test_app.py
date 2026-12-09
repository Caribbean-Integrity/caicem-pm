from datetime import date

import pytest

from app import create_app
from app.finance import compute_finance, evm_indicators
from app.models import Expense, FinanceSettings, WorkItem


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True,
                      "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/test.db"})
    return app.test_client()


def test_evm_indicators():
    r = evm_indicators(bac=1000, pv=500, ev=400, ac=500)
    assert r["cpi"] == 0.8 and r["spi"] == 0.8 and r["eac"] == 1250 and r["cv"] == -100


def test_evm_zero_safe():
    assert evm_indicators(bac=0, pv=0, ev=0, ac=0)["cpi"] is None


def _task(name, owner, start, days, pct=0):
    from datetime import timedelta
    return WorkItem(level="task", name=name, owner=owner, start=start,
                    finish=start + timedelta(days=days - 1), percent_complete=pct)


def test_finance_numbers():
    d0 = date(2027, 1, 1)
    leaves = [_task("Design", "Ana", d0, 10, pct=100),          # 10 days x 200 = 2,000, all earned
              _task("Build", "Luis", date(2027, 1, 11), 10, 50)]  # 10 days x 300 = 3,000, half earned
    settings = FinanceSettings(initial_costs=5000, expected_benefits=20000, benefit_months=10)
    expenses = [Expense(spent_on=date(2027, 1, 5), description="Invoice", amount=2500)]
    r = compute_finance(settings, [], {"Ana": 200, "Luis": 300}, leaves, expenses, today=date(2027, 1, 15))

    assert r["labour"] == 5000 and r["bac"] == 10000            # budget = initial + task costs
    assert r["roi"]["net"] == 10000 and r["roi"]["roi_pct"] == 100.0
    assert r["roi"]["bcr"] == 2.0 and r["roi"]["payback_months"] == 5.0   # 10,000 / 2,000 a month
    owners = {o["owner"]: o for o in r["owners"]}
    assert owners["Ana"]["planned"] == 2000 and owners["Luis"]["earned"] == 1500
    e = r["evm"]
    assert e["pv"] == 5000 + 2000 + 5 * 300   # initial + Design + 5 days of Build by Jan 15
    assert e["ev"] == 5000 + 2000 + 1500 and e["ac"] == 7500
    assert r["per_day"]["planned_today"] == 300
    # Burndown: starts at budget minus initial costs, ends at zero
    assert r["series"][0]["planned"] == 10000 - 5000 - 200
    assert r["series"][-1]["planned"] == 0
    assert r["series"][-1]["actual"] is None            # no actuals in the future


def test_finance_warns_about_missing_rates():
    r = compute_finance(None, [], {}, [_task("Build", "Luis", date(2027, 1, 1), 5)], [], today=date(2027, 1, 2))
    assert any("Luis" in w for w in r["warnings"])


def test_npv_is_lower_than_simple_net_benefit():
    settings = FinanceSettings(initial_costs=10000, expected_benefits=24000, benefit_months=12, discount_rate=10)
    r = compute_finance(settings, [], {}, [], [], today=date(2027, 1, 1))
    assert 0 < r["roi"]["npv"] < r["roi"]["net"]


@pytest.mark.parametrize("path", ["/", "/plans", "/finance", "/resources", "/issues", "/risks", "/upgrade"])
def test_pages_load(client, path):
    assert client.get(path).status_code == 200


def test_plan_hierarchy(client):
    client.post("/plans/add")                                  # milestone 1
    client.post("/plans/add", data={"parent_id": "1"})         # task 2 under it
    client.post("/plans/add", data={"parent_id": "2"})         # subtask 3 under that
    client.post("/plans/add", data={"parent_id": "3"})         # subtasks can't have children
    client.patch("/plans/1", json={"field": "name", "value": "Design done"})
    client.patch("/plans/2", json={"field": "name", "value": "Wireframes"})
    client.patch("/plans/3", json={"field": "name", "value": "Home page"})
    html = client.get("/plans").get_data(as_text=True)
    assert html.index("Design done") < html.index("Wireframes") < html.index("Home page")
    assert html.count('data-id="') == 3


def test_old_tasks_link_redirects(client):
    assert client.get("/tasks").headers["Location"].endswith("/plans")


def test_status_and_percent_stay_in_sync(client):
    client.post("/plans/add")
    r = client.patch("/plans/1", json={"field": "percent_complete", "value": "40"}).get_json()
    assert r["status"] == "In Progress"
    r = client.patch("/plans/1", json={"field": "status", "value": "Completed"}).get_json()
    assert r["percent_complete"] == 100 and r["health"] == "done"
    r = client.patch("/plans/1", json={"field": "status", "value": "Not started"}).get_json()
    assert r["percent_complete"] == 0


def test_bad_date_rejected(client):
    client.post("/plans/add")
    assert client.patch("/plans/1", json={"field": "start", "value": "not-a-date"}).status_code == 400


def test_health_colours():
    today = date(2026, 6, 11)  # day 10 of a 20-day item => should be 50% done
    item = WorkItem(start=date(2026, 6, 1), finish=date(2026, 6, 21), status="In Progress")
    assert item.expected_percent(today) == 50
    for pct, colour in [(60, "on-track"), (40, "at-risk"), (20, "behind"), (100, "done")]:
        item.percent_complete = pct
        assert item.health(today) == colour
    item.percent_complete = 0
    assert item.health(date(2026, 5, 1)) == "future"
    assert item.health(date(2026, 7, 1)) == "behind"   # past finish, not done
    assert WorkItem(percent_complete=0).health(today) == "none"


def test_finance_page_flow(client):
    client.post("/plans/add")
    client.patch("/plans/1", json={"field": "owner", "value": "Ana"})
    client.patch("/plans/1", json={"field": "start", "value": "2027-01-01"})
    client.patch("/plans/1", json={"field": "finish", "value": "2027-01-10"})
    assert "Ana" in client.get("/finance").get_data(as_text=True)   # owner gets a rate box
    client.post("/finance/roi", data={"initial_costs": "1,000", "expected_benefits": "$5000",
                                      "benefit_months": "12", "rate_owner": "Ana", "rate_value": "100",
                                      "line_description": ["Laptop", ""], "line_amount": ["1000", ""]})
    client.post("/finance/expenses", data={"description": "Invoice", "amount": "250", "spent_on": "2027-01-03"})
    html = client.get("/finance").get_data(as_text=True)
    assert "$2,000" in html          # budget: 1,000 initial + 10 days x 100
    assert "Laptop" in html and "Invoice" in html and "PREMIUM" in html


def test_risk_register(client):
    client.post("/risks", data={"form": "add", "title": "Vendor late", "probability": 4, "impact": 5})
    assert "Vendor late" in client.get("/risks").get_data(as_text=True)


def test_stakeholder_grid(client):
    client.post("/resources", data={"form": "stakeholder", "name": "CFO", "power": 9, "interest": 8})
    assert "CFO" in client.get("/resources").get_data(as_text=True)


FAKE_PLAN = [
    {"name": "Initiation", "owner": "Project Manager", "start_offset_days": 0, "duration_days": 5,
     "tasks": [
         {"name": "Write charter", "owner": "Project Manager", "start_offset_days": 0, "duration_days": 3,
          "subtasks": [{"name": "Draft scope", "owner": "Analyst", "start_offset_days": 0, "duration_days": 2}]},
         # Runs past the milestone's own finish: the milestone should stretch to cover it.
         {"name": "Kickoff meeting", "owner": "Sponsor", "start_offset_days": 6, "duration_days": 1, "subtasks": []},
     ]},
    {"name": "Delivery", "owner": "Team Lead", "start_offset_days": 7, "duration_days": 10, "tasks": []},
]


def test_generate_plan_adds_rows(client, monkeypatch):
    monkeypatch.setattr("app.routes.generate_plan", lambda description: FAKE_PLAN)
    r = client.post("/plans/generate", json={"description": "Build a new office intranet for 50 staff.",
                                             "start": "2027-01-04"})
    assert r.status_code == 200 and r.get_json() == {"milestones": 2}

    with client.application.app_context():
        rows = {w.name: w for w in WorkItem.query.all()}
        assert len(rows) == 5
        assert rows["Draft scope"].level == "subtask" and rows["Draft scope"].parent.name == "Write charter"
        assert rows["Write charter"].start == date(2027, 1, 4) and rows["Write charter"].finish == date(2027, 1, 6)
        assert rows["Initiation"].finish == date(2027, 1, 10)   # stretched to cover the kickoff task
        assert rows["Delivery"].start == date(2027, 1, 11)
        assert all(w.status == "Not started" and w.percent_complete == 0 for w in rows.values())


def test_generate_plan_needs_a_description(client):
    assert client.post("/plans/generate", json={"description": "too short"}).status_code == 400


def test_generate_plan_shows_claude_errors(client, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = client.post("/plans/generate", json={"description": "Build a new office intranet for 50 staff."})
    assert r.status_code == 502 and "ANTHROPIC_API_KEY" in r.get_json()["error"]


def test_home_plans_and_login_placeholder(client):
    html = client.get("/").get_data(as_text=True)
    assert 'id="intro"' in html and "Start free" in html
    for price in ("$0", "$4.99", "$9.99"):
        assert price in html
    assert "10 plans a month" in html and "200 questions a month" in html
    r = client.post("/login", data={"email": "a@b.com", "password": "x"}, follow_redirects=True)
    assert "Sign-in opens soon" in r.get_data(as_text=True)
    assert "Continue to secure payment" in client.get("/upgrade").get_data(as_text=True)


def test_methodology_quote_changes_monthly(client):
    from datetime import date
    from app.quotes import QUOTES, quote_of_the_month
    assert quote_of_the_month(date(2026, 12, 1)) == quote_of_the_month(date(2026, 12, 31))
    assert quote_of_the_month(date(2026, 12, 31))["text"] != quote_of_the_month(date(2027, 1, 1))["text"]
    year = {quote_of_the_month(date(2027, m, 15))["text"] for m in range(1, 13)}
    assert len(year) == min(12, len(QUOTES))
    page = client.get("/").get_data(as_text=True)
    assert "From the blog" not in page
    assert quote_of_the_month()["text"].replace("’", "&#39;")[:30] in page or quote_of_the_month()["text"][:30] in page


def test_upgrade_pages_and_free_has_no_claude(client):
    from app.routes import PLANS
    assert PLANS["free"]["limits"] == {"plans": 0, "questions": 0}
    assert PLANS["pro"]["limits"] == {"plans": 10, "questions": 200}
    assert PLANS["premium"]["limits"] == {"plans": 30, "questions": 300}
    assert "$4.99" in client.get("/upgrade/pro").get_data(as_text=True)
    assert "$9.99" in client.get("/upgrade/premium").get_data(as_text=True)
    assert client.get("/upgrade/free").status_code == 404


def test_coaches_use_sonnet_and_plans_use_opus(monkeypatch):
    from app import claude_client
    seen = []
    monkeypatch.setattr(claude_client, "_send", lambda model, **kw: seen.append(model) or '{"milestones": [{"name": "M", "owner": "PM", "start_offset_days": 0, "duration_days": 1, "tasks": []}]}')
    claude_client.ask_claude("people", "How do I handle a late reviewer?")
    claude_client.generate_plan("A small website project for a bakery, launched in six weeks.")
    assert seen == ["claude-sonnet-5-5", "claude-opus-5-5"]


def test_baseline_variances(client):
    app = client.application
    from app.baselines import compare, save_baseline
    from app.models import Baseline, WorkItem, db
    with app.app_context():
        m = WorkItem(level="milestone", name="Build", start=date(2027, 1, 4), finish=date(2027, 1, 29))
        t1 = WorkItem(level="task", parent=m, name="Design", start=date(2027, 1, 4), finish=date(2027, 1, 15))
        t2 = WorkItem(level="task", parent=m, name="Code", start=date(2027, 1, 18), finish=date(2027, 1, 29))
        t3 = WorkItem(level="task", parent=m, name="Old idea", start=date(2027, 1, 4), finish=date(2027, 1, 8))
        db.session.add_all([m, t1, t2, t3]); db.session.commit()
        b0 = save_baseline("Approved by sponsor")
        assert b0.number == 0 and len(b0.items) == 4

        t1.finish = date(2027, 1, 20)          # slipped 5 days
        t2.finish = date(2027, 1, 27)          # 2 days early
        m.finish = date(2027, 2, 3)
        db.session.delete(t3)
        db.session.add(WorkItem(level="task", parent=m, name="Testing", start=date(2027, 1, 25), finish=date(2027, 2, 3)))
        db.session.commit()

        result = compare(WorkItem.query.filter_by(level="milestone").all(), b0)
        assert result["rows"][t1.id]["finish_var"] == 5
        assert result["rows"][t2.id]["finish_var"] == -2
        assert [r.name for r in result["removed"]] == ["Old idea"]
        assert result["summary"]["finish_var"] == 5      # Jan 29 -> Feb 3
        assert result["summary"]["slipped"] == 1 and result["summary"]["ahead"] == 1
        assert result["summary"]["added"] == 1

    html = client.get("/plans").get_data(as_text=True)
    assert "<th>Baseline</th>" in html and "+5 days" in html and "−2 days" in html
    assert "NEW" in html and "Removed since Baseline 0" in html and "Approved by sponsor" in html
    assert "<th>Variance</th>" not in client.get("/plans?baseline=none").get_data(as_text=True)

    r = client.post("/plans/baseline", data={"reason": "Change request #1"}, follow_redirects=True)
    assert "Baseline 1 saved" in r.get_data(as_text=True)
    with app.app_context():
        assert Baseline.query.count() == 2


def test_baseline_needs_rows(client):
    r = client.post("/plans/baseline", follow_redirects=True)
    assert "Add some rows" in r.get_data(as_text=True)


def test_finance_baseline_locks_plan_and_shows_variance(client):
    from app.baselines import baseline_finance, finance_variance, save_baseline
    from app.finance import compute_finance
    from app.models import Baseline, OwnerRate, db, leaf_items
    app = client.application
    with app.app_context():
        d0 = date(2027, 1, 1)
        design = _task("Design", "Ana", d0, 10, pct=100)         # 10 days x 200 = 2,000
        build = _task("Build", "Luis", date(2027, 1, 11), 10, 50)  # 10 days x 300 = 3,000
        phase = WorkItem(level="milestone", name="Phase 1", children=[design, build])
        db.session.add_all([phase, FinanceSettings(id=1, initial_costs=5000, expected_benefits=20000, benefit_months=10),
                            OwnerRate(owner="Ana", daily_rate=200), OwnerRate(owner="Luis", daily_rate=300)])
        db.session.commit()
        b0 = save_baseline("Approved")
        assert b0.has_finance and b0.initial_costs == 5000

        # Since the baseline: Build slips 5 days and Luis's rate goes up.
        build.finish = date(2027, 1, 25)
        OwnerRate.query.filter_by(owner="Luis").one().daily_rate = 400
        db.session.commit()

        today = date(2027, 1, 15)
        base = baseline_finance(b0, today)
        assert base["bac"] == 10000
        now = compute_finance(db.session.get(FinanceSettings, 1), [], {"Ana": 200, "Luis": 400},
                              [design, build], [], today=today, baseline=base)
        assert now["bac"] == 5000 + 2000 + 15 * 400        # today's forecast: 13,000
        assert now["plan_bac"] == 10000                      # progress measured against the baseline
        e = now["evm"]
        assert e["pv"] == 5000 + 2000 + 5 * 300              # baseline planned value, not today's plan
        assert e["ev"] == 5000 + 2000 + 1500                 # 50% of Build's *baseline* cost
        rows = {r["label"]: r for r in finance_variance(base, now)}
        assert rows["Total budget (BAC)"]["diff"] == 3000 and rows["Total budget (BAC)"]["good"] is False
        assert rows["Return on investment"]["now"] < rows["Return on investment"]["base"]

    html = client.get("/finance").get_data(as_text=True)
    assert "Baseline 0 vs now" in html and "+$3,000" in html and "Measured against" in html
    assert "Baseline 0 vs now" not in client.get("/finance?baseline=none").get_data(as_text=True)


def test_old_baselines_without_finance(client):
    from app.models import Baseline, db
    with client.application.app_context():
        db.session.add(Baseline(number=0, reason="Dates only")); db.session.commit()
    html = client.get("/finance").get_data(as_text=True)
    assert "only tracks dates" in html


def test_upgrade_adds_baseline_finance_columns(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE baseline (id INTEGER PRIMARY KEY, number INTEGER NOT NULL, reason VARCHAR(300), created_at DATETIME NOT NULL)")
    con.commit(); con.close()
    create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})
    cols = {r[1] for r in sqlite3.connect(path).execute("PRAGMA table_info(baseline)")}
    assert {"initial_costs", "expected_benefits", "rates_json"} <= cols
