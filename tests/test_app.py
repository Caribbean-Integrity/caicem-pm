import os
from datetime import date, timedelta

import pytest

from app import create_app
from app.finance import compute_finance, evm_indicators
from app.models import Expense, FinanceSettings, User, WorkItem


def _make_app(tmp_path, **extra):
    """A fresh app with an empty database: SQLite by default, or the PostgreSQL database in
    TEST_DATABASE_URL (to check the live database works: README, "Going live")."""
    pg = os.environ.get("TEST_DATABASE_URL")
    app = create_app({"TESTING": True, "WTF_CSRF_ENABLED": False,
                      "SQLALCHEMY_DATABASE_URI": pg or f"sqlite:///{tmp_path}/test.db", **extra})
    if pg:
        from app.models import db
        with app.app_context():
            db.drop_all()
            db.create_all()
    return app


def _signup(client, email="pm@example.com", password="correct horse", name="Test PM", plan="premium"):
    """Create an account. Most tests use every feature, so it's Premium unless asked otherwise."""
    r = client.post("/signup", data={"name": name, "email": email, "password": password})
    _set_plan(client.application, email, plan)
    return r


def _set_plan(app, email, plan, status="active"):
    from app.models import db
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        if user:
            user.plan, user.plan_status = plan, (status if plan != "free" else None)
            db.session.commit()


@pytest.fixture
def client(tmp_path):
    """A browser that is logged in as user 1."""
    c = _make_app(tmp_path).test_client()
    _signup(c)
    return c


@pytest.fixture
def anon(tmp_path):
    """A browser that isn't logged in."""
    return _make_app(tmp_path).test_client()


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


def test_home_plans_and_welcome_box(client):
    html = client.get("/").get_data(as_text=True)
    assert 'id="intro"' in html and "Start free" in html
    for price in ("$0", "$4.99", "$9.99"):
        assert price in html
    assert "10 plans a month" in html and "200 questions a month" in html
    assert "Open my Project Plans" in html                       # logged in: welcome box, not log in form
    assert "You're on <strong>Premium" in client.get("/upgrade").get_data(as_text=True).replace("&#39;", "'")
    _set_plan(client.application, "pm@example.com", "free")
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
        m = WorkItem(user_id=1, level="milestone", name="Build", start=date(2027, 1, 4), finish=date(2027, 1, 29))
        t1 = WorkItem(user_id=1, level="task", parent=m, name="Design", start=date(2027, 1, 4), finish=date(2027, 1, 15))
        t2 = WorkItem(user_id=1, level="task", parent=m, name="Code", start=date(2027, 1, 18), finish=date(2027, 1, 29))
        t3 = WorkItem(user_id=1, level="task", parent=m, name="Old idea", start=date(2027, 1, 4), finish=date(2027, 1, 8))
        db.session.add_all([m, t1, t2, t3]); db.session.commit()
        b0 = save_baseline(db.session.get(User, 1), "Approved by sponsor")
        assert b0.number == 0 and len(b0.items) == 4

        t1.finish = date(2027, 1, 20)          # slipped 5 days
        t2.finish = date(2027, 1, 27)          # 2 days early
        m.finish = date(2027, 2, 3)
        db.session.delete(t3)
        db.session.add(WorkItem(user_id=1, level="task", parent=m, name="Testing", start=date(2027, 1, 25), finish=date(2027, 2, 3)))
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
        for t in (design, build):
            t.user_id = 1
        phase = WorkItem(user_id=1, level="milestone", name="Phase 1", children=[design, build])
        db.session.add_all([phase, FinanceSettings(user_id=1, initial_costs=5000, expected_benefits=20000, benefit_months=10),
                            OwnerRate(user_id=1, owner="Ana", daily_rate=200), OwnerRate(user_id=1, owner="Luis", daily_rate=300)])
        db.session.commit()
        b0 = save_baseline(db.session.get(User, 1), "Approved")
        assert b0.has_finance and b0.initial_costs == 5000

        # Since the baseline: Build slips 5 days and Luis's rate goes up.
        build.finish = date(2027, 1, 25)
        OwnerRate.query.filter_by(user_id=1, owner="Luis").one().daily_rate = 400
        db.session.commit()

        today = date(2027, 1, 15)
        base = baseline_finance(b0, today)
        assert base["bac"] == 10000
        now = compute_finance(FinanceSettings.query.filter_by(user_id=1).one(), [], {"Ana": 200, "Luis": 400},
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
        db.session.add(Baseline(user_id=1, number=0, reason="Dates only")); db.session.commit()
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



# ---- Accounts -----------------------------------------------------------------
def test_pages_need_login(anon):
    for path in ["/plans", "/finance", "/resources", "/issues", "/risks"]:
        r = anon.get(path)
        assert r.status_code == 302 and "/login?next=" in r.headers["Location"]
    assert anon.patch("/plans/1", json={"field": "name", "value": "x"}).status_code == 401
    assert anon.get("/").status_code == 200 and anon.get("/upgrade/pro").status_code == 200


def test_signup_login_logout(anon):
    r = _signup(anon, email="Ana@Example.com")
    assert r.status_code == 302
    assert "Ana@Example.com" not in anon.get("/plans").get_data(as_text=True)  # stored lower-case
    anon.post("/logout")
    assert anon.get("/plans").status_code == 302
    bad = anon.post("/login", data={"email": "ana@example.com", "password": "wrong password"})
    assert bad.status_code == 401 and "incorrect" in bad.get_data(as_text=True)
    ok = anon.post("/login?next=/finance", data={"email": "ANA@example.com", "password": "correct horse"})
    assert ok.status_code == 302 and ok.headers["Location"].endswith("/finance")


def test_signup_checks(anon):
    assert _signup(anon, email="not-an-email").status_code == 400
    assert _signup(anon, password="short").status_code == 400
    _signup(anon); anon.post("/logout")
    r = _signup(anon)
    assert r.status_code == 400 and "already an account" in r.get_data(as_text=True)


def test_login_never_redirects_to_other_sites(anon):
    _signup(anon); anon.post("/logout")
    for evil in ["https://evil.example", "//evil.example", "/\\evil.example"]:
        r = anon.post("/login?next=" + evil, data={"email": "pm@example.com", "password": "correct horse"})
        assert r.headers["Location"].endswith("/plans")
        anon.post("/logout")


def test_each_customer_sees_only_their_own_data(tmp_path):
    app = _make_app(tmp_path)
    ana, luis = app.test_client(), app.test_client()
    _signup(ana, email="ana@example.com"); _signup(luis, email="luis@example.com")
    ana.post("/plans/add")
    ana.post("/risks", data={"form": "add", "title": "Ana's secret risk", "impact": 3})
    ana.post("/finance/roi", data={"rate_owner": "Developer", "rate_value": "500"})
    luis.post("/finance/roi", data={"rate_owner": "Developer", "rate_value": "300"})  # same owner name is fine

    assert "New milestone" in ana.get("/plans").get_data(as_text=True)
    assert "New milestone" not in luis.get("/plans").get_data(as_text=True)
    assert "Ana's secret risk" not in luis.get("/risks").get_data(as_text=True)
    # Luis can't read, change or delete Ana's rows by guessing their ids.
    assert luis.patch("/plans/1", json={"field": "name", "value": "hacked"}).status_code == 404
    assert luis.post("/plans/1/delete").status_code == 404
    assert luis.post("/register/1/delete").status_code == 404
    assert luis.post("/plans/add", data={"parent_id": "1"}).status_code == 302
    assert "hacked" not in ana.get("/plans").get_data(as_text=True)
    with app.app_context():
        from app.models import OwnerRate
        assert {r.daily_rate for r in OwnerRate.query.filter_by(owner="Developer")} == {500, 300}
        assert WorkItem.query.filter_by(user_id=2).count() == 1     # Luis's "+" made his own milestone


def test_first_account_takes_over_data_from_before_accounts(tmp_path):
    app = _make_app(tmp_path)
    with app.app_context():
        from app.models import db
        db.session.add(WorkItem(level="milestone", name="Old plan from before accounts")); db.session.commit()
    first, second = app.test_client(), app.test_client()
    _signup(first, email="owner@example.com")
    _signup(second, email="second@example.com")
    assert "Old plan from before accounts" in first.get("/plans").get_data(as_text=True)
    assert "Old plan from before accounts" not in second.get("/plans").get_data(as_text=True)


def test_csrf_blocks_forged_posts(tmp_path):
    c = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/csrf.db"}).test_client()
    assert c.post("/signup", data={"email": "x@example.com", "password": "correct horse"}).status_code == 400
    html = c.get("/signup").get_data(as_text=True)
    assert 'name="csrf-token"' in html


class _FakeGoogle:
    def __init__(self, userinfo):
        self.userinfo = userinfo

    def authorize_access_token(self):
        return {"userinfo": self.userinfo}


def _google_app(tmp_path, monkeypatch, userinfo):
    app = _make_app(tmp_path, GOOGLE_CLIENT_ID="id", GOOGLE_CLIENT_SECRET="secret")
    from app import auth
    monkeypatch.setattr(auth.oauth, "google", _FakeGoogle(userinfo))
    return app


def test_google_sign_in_creates_and_links_accounts(tmp_path, monkeypatch):
    info = {"sub": "g-123", "email": "Pm@Example.com", "email_verified": True, "name": "Google PM"}
    app = _google_app(tmp_path, monkeypatch, info)
    c = app.test_client()
    _signup(c, email="pm@example.com"); c.post("/logout")          # an existing password account
    r = c.get("/login/google/callback")
    assert r.status_code == 302 and r.headers["Location"].endswith("/plans")
    with app.app_context():
        users = User.query.all()
        assert len(users) == 1 and users[0].google_sub == "g-123"   # linked, not duplicated
    assert c.get("/plans").status_code == 200

    other = app.test_client()
    info.update(sub="g-999", email="new@example.com")
    other.get("/login/google/callback")
    with app.app_context():
        assert User.query.filter_by(email="new@example.com").one().password_hash is None


def test_google_needs_a_verified_email(tmp_path, monkeypatch):
    app = _google_app(tmp_path, monkeypatch, {"sub": "g-1", "email": "x@example.com", "email_verified": False})
    c = app.test_client()
    r = c.get("/login/google/callback", follow_redirects=True)
    assert "confirm an email address" in r.get_data(as_text=True)
    assert c.get("/plans").status_code == 302


def test_google_not_set_up_yet(anon):
    r = anon.get("/login/google", follow_redirects=True)
    assert "GOOGLE_CLIENT_ID" in r.get_data(as_text=True)


def test_upgrade_owner_rates_table_allows_same_owner_per_account(tmp_path):
    import sqlite3
    path = tmp_path / "old_rates.db"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE owner_rate (id INTEGER PRIMARY KEY, owner VARCHAR(100) NOT NULL UNIQUE, daily_rate FLOAT NOT NULL)")
    con.execute("INSERT INTO owner_rate (owner, daily_rate) VALUES ('Developer', 450)")
    con.commit(); con.close()
    app = create_app({"TESTING": True, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{path}"})
    with app.app_context():
        from app.models import OwnerRate, db
        db.session.add(OwnerRate(user_id=2, owner="Developer", daily_rate=300)); db.session.commit()
        assert OwnerRate.query.count() == 2


# ---- Forgot password ----------------------------------------------------------
import re as _re

from app import mailer as _mailer


def _reset_link(app):
    """The path of the reset link in the newest printed email."""
    body = _mailer.outbox[-1].get_content()
    return _re.search(r"http://localhost(/reset-password/\S+)", body).group(1)


def _ask_reset(c, email="pm@example.com"):
    return c.post("/forgot-password", data={"email": email})


@pytest.fixture(autouse=True)
def _empty_outbox():
    _mailer.outbox.clear()
    yield
    _mailer.outbox.clear()


def test_forgot_password_link_on_login_pages(anon):
    assert b'href="/forgot-password"' in anon.get("/login").data
    assert b'href="/forgot-password"' in anon.get("/").data


def test_forgot_password_unknown_email_same_reply_no_email(anon):
    r = _ask_reset(anon, "nobody@example.com")
    assert r.status_code == 200 and b"we've emailed it a link" in r.data.replace(b"&#39;", b"'")
    assert _mailer.outbox == []


def test_reset_password_flow(client):
    app = client.application
    client.post("/logout")
    r = _ask_reset(client, "PM@Example.com ")
    assert b"we've emailed it a link" in r.data.replace(b"&#39;", b"'")
    assert len(_mailer.outbox) == 1 and _mailer.outbox[0]["To"] == "pm@example.com"
    link = _reset_link(app)
    assert client.get(link).status_code == 200
    r = client.post(link, data={"password": "brand new pass", "confirm": "brand new pass"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/plans")
    assert client.get("/plans").status_code == 200  # logged in
    client.post("/logout")
    assert client.post("/login", data={"email": "pm@example.com", "password": "correct horse"}).status_code == 401
    assert client.post("/login", data={"email": "pm@example.com", "password": "brand new pass"}).status_code == 302
    # The link works only once.
    assert client.get(link).status_code == 400


def test_reset_rejects_short_or_mismatched(client):
    _ask_reset(client)
    link = _reset_link(client.application)
    assert client.post(link, data={"password": "short", "confirm": "short"}).status_code == 400
    assert client.post(link, data={"password": "long enough 1", "confirm": "long enough 2"}).status_code == 400
    # Still the old password, and the link still works.
    assert client.get(link).status_code == 200


def test_reset_link_expires_and_tampering_fails(client, monkeypatch):
    from app import auth
    _ask_reset(client)
    link = _reset_link(client.application)
    assert client.get(link + "x").status_code == 400
    monkeypatch.setattr(auth, "RESET_MAX_AGE", -1)
    r = client.get(link)
    assert r.status_code == 400 and b"Send me a new link" in r.data


def test_reset_email_throttled(client):
    _ask_reset(client)
    _ask_reset(client)
    assert len(_mailer.outbox) == 1


def test_reset_logs_out_other_devices(client):
    other = client.application.test_client()
    other.post("/login", data={"email": "pm@example.com", "password": "correct horse"})
    assert other.get("/plans").status_code == 200
    _ask_reset(client)
    client.post(_reset_link(client.application), data={"password": "brand new pass", "confirm": "brand new pass"})
    assert client.get("/plans").status_code == 200       # the device that reset stays in
    assert other.get("/plans").status_code == 302        # the other one is logged out


def test_google_only_account_can_set_password(anon):
    from app.models import User, db
    app = anon.application
    with app.app_context():
        db.session.add(User(email="g@example.com", google_sub="123"))
        db.session.commit()
    _ask_reset(anon, "g@example.com")
    anon.post(_reset_link(app), data={"password": "now a password", "confirm": "now a password"})
    anon.post("/logout")
    assert anon.post("/login", data={"email": "g@example.com", "password": "now a password"}).status_code == 302


def test_old_style_login_cookie_is_ignored(anon):
    from app.auth import load_user
    with anon.application.app_context():
        assert load_user("1") is None and load_user("abc.def") is None


# ---- Plans, limits and Stripe ---------------------------------------------------
import hashlib as _hashlib
import hmac as _hmac
import json as _json
import time as _time

STRIPE = {"STRIPE_SECRET_KEY": "sk_test_x", "STRIPE_PRICE_PRO": "price_pro", "STRIPE_PRICE_PREMIUM": "price_prem",
          "STRIPE_WEBHOOK_SECRET": "whsec_test"}


class _Obj:
    """Stands in for a Stripe object."""
    def __init__(self, **d):
        self.__dict__.update(d)
        self._d = d

    def to_dict(self):
        return self._d


def _sub(status="active", price="price_prem", sub_id="sub_1", customer="cus_1", cancel=False):
    return {"id": sub_id, "status": status, "customer": customer, "cancel_at_period_end": cancel,
            "metadata": {"user_id": "1"},
            "items": {"data": [{"price": {"id": price}, "current_period_end": 1798761600}]}}


def _user(app, email="pm@example.com"):
    with app.app_context():
        u = User.query.filter_by(email=email).first()
        return {k: getattr(u, k) for k in ("plan", "plan_status", "stripe_customer_id", "stripe_subscription_id",
                                           "plan_cancels", "plan_renews_at")}


@pytest.fixture
def free(tmp_path):
    c = _make_app(tmp_path, **STRIPE).test_client()
    _signup(c, plan="free")
    return c


def test_free_plan_locks_claude_finance_and_baselines(free, monkeypatch):
    called = []
    monkeypatch.setattr("app.routes.generate_plan", lambda d: called.append(d) or FAKE_PLAN)
    monkeypatch.setattr("app.routes.ask_claude", lambda *a: called.append(a) or "answer")
    r = free.get("/finance")
    assert r.status_code == 302 and r.headers["Location"].endswith("/upgrade/premium")
    assert free.post("/finance/roi", data={}).status_code == 302
    assert free.post("/plans/baseline").headers["Location"].endswith("/upgrade/premium")
    r = free.post("/plans/generate", json={"description": "Build a new office intranet for 50 staff."})
    assert r.status_code == 402 and "Pro and Premium" in r.get_json()["error"]
    html = free.post("/risks", data={"form": "ask", "question": "What now?"}).get_data(as_text=True)
    assert "Claude coaching is part of the Pro and Premium plans" in html
    assert called == []                                            # Claude was never asked
    page = free.get("/plans").get_data(as_text=True)
    assert 'id="open-generate"' not in page and 'href="/upgrade/pro"' in page
    assert 'id="open-baseline"' not in page and "Claude coaching is part of" in free.get("/issues").get_data(as_text=True)


def test_pro_monthly_limits(free, monkeypatch):
    app = free.application
    _set_plan(app, "pm@example.com", "pro")
    monkeypatch.setattr("app.routes.generate_plan", lambda d: FAKE_PLAN)
    monkeypatch.setattr("app.routes.ask_claude", lambda *a: "Talk to them early.")
    body = {"description": "Build a new office intranet for 50 staff."}
    for _ in range(10):
        assert free.post("/plans/generate", json=body).status_code == 200
    r = free.post("/plans/generate", json=body)
    assert r.status_code == 402 and "all 10 Generate Plan uses" in r.get_json()["error"].replace("&#39;", "'")
    assert "Premium gives you 30" in r.get_json()["error"]
    assert "questions left" not in free.get("/resources").get_data(as_text=True)  # no counter shown
    assert "Talk to them early." in free.post("/resources", data={"form": "ask", "question": "Hi?"}).get_data(as_text=True)
    assert free.get("/finance").status_code == 302                  # Finance stays Premium
    html = free.get("/account/plan").get_data(as_text=True)
    assert "10 of 10" in html and "1 of 200" in html


def test_failed_claude_calls_are_not_counted(free, monkeypatch):
    from app.claude_client import ClaudeError
    _set_plan(free.application, "pm@example.com", "pro")

    def boom(*a):
        raise ClaudeError("Claude is busy right now.")
    monkeypatch.setattr("app.routes.ask_claude", boom)
    assert "Claude is busy" in free.post("/issues", data={"form": "ask", "question": "?"}).get_data(as_text=True)
    assert "0 of 200" in free.get("/account/plan").get_data(as_text=True)


def test_free_premium_emails(tmp_path):
    c = _make_app(tmp_path, FREE_PREMIUM_EMAILS=" Boss@Example.com, other@example.com").test_client()
    _signup(c, email="boss@example.com", plan="free")
    assert c.get("/finance").status_code == 200
    assert "at no cost" in c.get("/account/plan").get_data(as_text=True)


def test_checkout_without_stripe_keys(anon):
    _signup(anon, plan="free")
    r = anon.post("/billing/checkout/premium", follow_redirects=True)
    assert "Payments aren" in r.get_data(as_text=True) and "Continue to secure payment" in r.get_data(as_text=True)


def test_upgrade_page_logged_out(tmp_path):
    html = _make_app(tmp_path, **STRIPE).test_client().get("/upgrade/pro").get_data(as_text=True)
    assert "Create account to continue" in html and "$4.99" in html


def test_checkout_sends_to_stripe(free, monkeypatch):
    import stripe
    seen = {}
    monkeypatch.setattr(stripe.checkout.Session, "create",
                        lambda **kw: seen.update(kw) or _Obj(url="https://checkout.stripe.com/c/pay/cs_test_1"))
    r = free.post("/billing/checkout/pro")
    assert r.status_code == 303 and r.headers["Location"] == "https://checkout.stripe.com/c/pay/cs_test_1"
    assert seen["mode"] == "subscription" and seen["line_items"] == [{"price": "price_pro", "quantity": 1}]
    assert seen["customer_email"] == "pm@example.com" and seen["client_reference_id"] == "1"
    assert seen["success_url"].endswith("/billing/success?session_id={CHECKOUT_SESSION_ID}")


def test_success_page_turns_on_the_plan(free, monkeypatch):
    import stripe
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda sid, **kw: _Obj(
        id=sid, client_reference_id="1", subscription=_sub()))
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda sid, **kw: _sub())  # the plan page re-checks
    r = free.get("/billing/success?session_id=cs_test_1", follow_redirects=True)
    assert "Welcome to Premium!" in r.get_data(as_text=True)
    u = _user(free.application)
    assert u["plan"] == "premium" and u["stripe_customer_id"] == "cus_1" and u["plan_renews_at"].year == 2027
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda sid: _Obj(**_sub()))
    assert free.get("/finance").status_code == 200
    assert "Manage billing" in free.get("/account/plan").get_data(as_text=True)


def test_someone_elses_checkout_session_is_ignored(free, monkeypatch):
    import stripe
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda sid, **kw: _Obj(
        id=sid, client_reference_id="99", subscription=_sub()))
    free.get("/billing/success?session_id=cs_test_1")
    assert _user(free.application)["plan"] == "free"


def _signed(payload, secret="whsec_test"):
    t = str(int(_time.time()))
    sig = _hmac.new(secret.encode(), f"{t}.{payload}".encode(), _hashlib.sha256).hexdigest()
    return {"Stripe-Signature": f"t={t},v1={sig}", "Content-Type": "application/json"}


def test_webhook_updates_and_cancels(tmp_path, monkeypatch):
    import stripe
    app = _make_app(tmp_path, WTF_CSRF_ENABLED=True, **STRIPE)   # the webhook must work with CSRF on
    c = app.test_client()
    with app.app_context():
        from app.models import db
        db.session.add(User(email="pm@example.com", stripe_customer_id="cus_1"))
        db.session.commit()
    state = {"sub": _sub(price="price_pro")}
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda sid: _Obj(**state["sub"]))

    def send(kind, obj):
        payload = _json.dumps({"id": "evt_1", "type": kind, "data": {"object": obj}})
        return c.post("/billing/webhook", data=payload, headers=_signed(payload))

    assert c.post("/billing/webhook", data="{}", headers={"Stripe-Signature": "t=1,v1=bad"}).status_code == 400
    assert send("customer.subscription.created", state["sub"]).status_code == 200
    assert _user(app)["plan"] == "pro"
    state["sub"] = _sub(price="price_pro", cancel=True)
    send("customer.subscription.updated", state["sub"])
    assert _user(app)["plan"] == "pro" and _user(app)["plan_cancels"] is True
    state["sub"] = _sub(price="price_pro", status="canceled")
    send("customer.subscription.deleted", state["sub"])
    assert _user(app)["plan"] == "free"


def test_webhook_checkout_completed_links_the_customer(tmp_path, monkeypatch):
    import stripe
    app = _make_app(tmp_path, **STRIPE)
    c = app.test_client()
    _signup(c, plan="free")
    monkeypatch.setattr(stripe.Subscription, "retrieve", lambda sid: _Obj(**_sub(customer="cus_9", sub_id=sid)))
    payload = _json.dumps({"type": "checkout.session.completed", "data": {"object": {
        "mode": "subscription", "client_reference_id": "1", "subscription": "sub_9", "customer": "cus_9"}}})
    assert c.post("/billing/webhook", data=payload, headers=_signed(payload)).status_code == 200
    u = _user(app)
    assert u["plan"] == "premium" and u["stripe_customer_id"] == "cus_9" and u["stripe_subscription_id"] == "sub_9"


# ---- PDF reports --------------------------------------------------------------------
def test_plan_report(client, monkeypatch):
    monkeypatch.setattr("app.routes.generate_plan", lambda d: FAKE_PLAN)
    client.post("/plans/generate", json={"description": "Build a new office intranet for 50 staff.", "start": "2027-01-04"})
    client.post("/risks", data={"form": "add", "title": "Vendor late", "probability": 4, "impact": 5})
    client.post("/issues", data={"form": "add", "title": "Closed thing", "status": "Closed"})
    page = client.get("/plans").get_data(as_text=True)
    assert "/plans/report?baseline=none&amp;print=1" in page
    html = client.get("/plans/report").get_data(as_text=True)
    assert "Project status report" in html and "Prepared by Test PM" in html
    assert "Draft scope" in html and 'class="tl-bar' in html and "Jan 4" in html
    assert "Vendor late" in html and "Closed thing" not in html            # closed items are left out
    assert "window.print()" in client.get("/plans/report?print=1").get_data(as_text=True)


def test_plan_report_with_baseline(client, monkeypatch):
    monkeypatch.setattr("app.routes.generate_plan", lambda d: FAKE_PLAN)
    client.post("/plans/generate", json={"description": "Build a new office intranet for 50 staff.", "start": "2027-01-04"})
    client.post("/plans/baseline", data={"reason": "Approved by sponsor"})
    html = client.get("/plans/report").get_data(as_text=True)
    assert "Compared with Baseline 0" in html and ">Variance<" in html and "On baseline" in html


def test_finance_report(client):
    client.post("/finance/roi", data={"initial_costs": "1,000", "expected_benefits": "5000"})
    client.post("/finance/expenses", data={"description": "Invoice 12", "amount": "250", "spent_on": "2027-01-03"})
    html = client.get("/finance/report").get_data(as_text=True)
    assert "Finance report" in html and "Return on investment" in html and "Invoice 12" in html
    assert "/finance/report?baseline=none&amp;print=1" in client.get("/finance").get_data(as_text=True)


def test_reports_are_premium(free):
    r = free.get("/plans/report")
    assert r.status_code == 302 and r.headers["Location"].endswith("/upgrade/premium")
    assert free.get("/finance/report").status_code == 302
    assert 'href="/upgrade/premium" title="PDF reports' in free.get("/plans").get_data(as_text=True)


def test_reports_need_login(anon):
    assert anon.get("/plans/report").status_code == 302 and anon.get("/finance/report").status_code == 302


def test_claude_calls_print_their_cost(monkeypatch, capsys):
    from types import SimpleNamespace as NS
    from app import claude_client
    reply = NS(model="claude-sonnet-5-5", stop_reason="end_turn", content=[NS(type="text", text="Talk to them.")],
               usage=NS(input_tokens=1200, output_tokens=800))
    fake = NS(beta=NS(messages=NS(create=lambda **kw: reply)))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(claude_client.anthropic, "Anthropic", lambda: fake)
    assert claude_client.ask_claude("people", "How do I handle a late reviewer?") == "Talk to them."
    assert "1,200 tokens in, 800 out, about $0.010" in capsys.readouterr().out


# ---- Spanish (Puerto Rico) ----

def test_every_spanish_line_is_translated():
    """Each English line in the site has a Spanish version with the same %(placeholders)s."""
    import re
    from babel.messages.pofile import read_po
    po = os.path.join(os.path.dirname(__file__), "..", "app", "translations", "es", "LC_MESSAGES", "messages.po")
    catalog = read_po(open(po, "rb"))
    holes = lambda s: sorted(set(re.findall(r"%\(\w+\)[sd]", s)))
    problems = []
    for m in catalog:
        if not m.id:
            continue
        ids = m.id if isinstance(m.id, tuple) else (m.id,)
        strings = m.string if isinstance(m.string, tuple) else (m.string,)
        if not all(strings):
            problems.append(f"missing: {ids[0]}")
        elif any(holes(s) != holes(ids[-1]) for s in strings):
            problems.append(f"placeholders differ: {ids[0]}")
    assert not problems, problems


def test_language_switch(client):
    html = client.get("/plans").get_data(as_text=True)
    assert '<html lang="en">' in html and "Project Plans" in html
    r = client.get("/language/es?next=/plans")
    assert r.status_code == 302 and r.headers["Location"].endswith("/plans")
    html = client.get("/plans").get_data(as_text=True)
    assert '<html lang="es">' in html and "Planes de proyecto" in html and "Guardar línea base" in html
    client.get("/language/en?next=/plans")
    assert "Project Plans" in client.get("/plans").get_data(as_text=True)


def test_language_switch_only_goes_to_this_site(client):
    assert client.get("/language/es?next=https://evil.example/").headers["Location"].endswith("/")
    assert "evil" not in client.get("/language/es?next=//evil.example").headers["Location"]


def test_language_is_remembered_on_the_account(tmp_path):
    app = _make_app(tmp_path)
    c = app.test_client()
    _signup(c)
    c.get("/language/es")
    c2 = app.test_client()          # a new browser: logs in, gets Spanish without clicking
    c2.post("/login", data={"email": "pm@example.com", "password": "correct horse"})
    assert "Planes de proyecto" in c2.get("/plans").get_data(as_text=True)


def test_browser_language_picks_spanish(anon):
    html = anon.get("/", headers={"Accept-Language": "es-PR,es;q=0.9"}).get_data(as_text=True)
    assert "Escoge tu plan" in html and "Iniciar sesión" in html


def test_every_page_renders_in_spanish(client):
    client.get("/language/es")
    for path in ["/", "/plans", "/finance", "/resources", "/issues", "/risks", "/account/plan",
                 "/upgrade/pro", "/plans/report", "/finance/report"]:
        r = client.get(path)
        assert r.status_code == 200, path
        assert '<html lang="es">' in r.get_data(as_text=True), path
    client.post("/logout")
    for path in ["/login", "/signup", "/forgot-password"]:
        assert client.get(path).status_code == 200, path


def test_spanish_dates_and_statuses(client):
    client.post("/plans/add")
    with client.application.app_context():
        from app.models import WorkItem, db
        item = WorkItem.query.first()
        item.start, item.finish, item.status = date(2027, 1, 4), date(2027, 3, 15), "In Progress"
        db.session.commit()
    client.get("/language/es")
    html = client.get("/plans").get_data(as_text=True)
    assert "15 mar 2027" in html and ">En progreso<" in html and 'value="In Progress"' in html


def test_fdate_formats_by_language(client):
    from app.i18n import fdate
    with client.application.test_request_context():
        assert fdate(date(2027, 3, 15), "long") == "March 15, 2027"
    with client.application.test_request_context(headers={"Accept-Language": "es"}):
        assert fdate(date(2027, 3, 15), "long") == "15 de marzo de 2027"
        assert fdate("2027-03-15", "day") == "15 mar"


def test_claude_answers_in_spanish(client, monkeypatch):
    from app import claude_client
    seen = []
    monkeypatch.setattr(claude_client, "_send", lambda model, **kw: seen.append(kw["system"]) or "Habla con ellos.")
    client.get("/language/es")
    with client.application.test_request_context(headers={"Accept-Language": "es"}):
        claude_client.ask_claude("people", "¿Cómo manejo a un revisor que llega tarde?")
    assert "Puerto Rico" in str(seen[-1])
    with client.application.test_request_context():
        claude_client.ask_claude("people", "How do I handle a late reviewer?")
    assert "Puerto Rico" not in str(seen[-1])


def test_stripe_checkout_in_spanish(free, monkeypatch):
    import stripe
    seen = {}
    monkeypatch.setattr(stripe.checkout.Session, "create",
                        lambda **kw: seen.update(kw) or _Obj(url="https://checkout.stripe.com/c/pay/cs_test_1"))
    free.get("/language/es")
    free.post("/billing/checkout/pro")
    assert seen["locale"] == "es-419"


def test_flash_messages_in_spanish(anon):
    anon.get("/language/es")
    r = anon.post("/login", data={"email": "nobody@example.com", "password": "wrong"})
    assert "El correo o la contraseña no son correctos" in r.get_data(as_text=True)


def test_footer_shows_contact_on_every_page(anon):
    for path in ["/", "/login", "/signup"]:
        html = anon.get(path).get_data(as_text=True)
        assert 'href="mailto:support@caicem.com"' in html and 'href="https://caicem.com"' in html, path
    anon.get("/language/es")
    assert "Contacto:" in anon.get("/").get_data(as_text=True)



def test_footer_links_meditation_app_privacy_policy(anon):
    html = anon.get("/").get_data(as_text=True)
    assert 'Caicem Meditation App | <a href="/static/caicem-meditations-privacy.html">Privacy Policy</a>' in html
    assert anon.get("/static/caicem-meditations-privacy.html").status_code == 200
    anon.get("/language/es")
    es = anon.get("/").get_data(as_text=True)
    assert 'App de Meditación Caicem | <a href="/static/caicem-meditations-privacy.html#espanol">Política de privacidad</a>' in es

# ---- Wrong-password limit ----

def _wrong(c, email="pm@example.com", ip="1.1.1.1"):
    return c.post("/login", data={"email": email, "password": "wrong guess"},
                  environ_base={"REMOTE_ADDR": ip}).status_code


def test_five_wrong_passwords_pause_logging_in(client):
    client.post("/logout")
    assert [_wrong(client) for _ in range(5)] == [401] * 5
    # Even the right password is refused while paused, so guessing can't continue.
    r = client.post("/login", data={"email": "pm@example.com", "password": "correct horse"},
                    environ_base={"REMOTE_ADDR": "1.1.1.1"})
    assert r.status_code == 429 and b"wait 15 minutes" in r.data
    # Another account is not affected.
    _signup(client.application.test_client(), email="other@example.com")
    assert client.post("/login", data={"email": "other@example.com", "password": "correct horse"},
                       environ_base={"REMOTE_ADDR": "2.2.2.2"}).status_code == 302


def test_login_unpauses_after_the_window(client, monkeypatch):
    from datetime import datetime as real_dt, timedelta
    from app import auth
    client.post("/logout")
    for _ in range(5):
        _wrong(client)

    class Later(real_dt):
        @classmethod
        def now(cls, tz=None):
            return real_dt.now() + timedelta(minutes=16)
    monkeypatch.setattr(auth, "datetime", Later)
    assert client.post("/login", data={"email": "pm@example.com", "password": "correct horse"}).status_code == 302


def test_right_password_resets_the_count(client):
    client.post("/logout")
    for _ in range(4):
        _wrong(client)
    assert client.post("/login", data={"email": "pm@example.com", "password": "correct horse"}).status_code == 302
    client.post("/logout")
    assert [_wrong(client) for _ in range(4)] == [401] * 4   # starts again from zero


def test_password_reset_unlocks_logging_in(client):
    client.post("/logout")
    for _ in range(5):
        _wrong(client)
    _ask_reset(client, "pm@example.com")
    link = _reset_link(client.application)
    client.post(link, data={"password": "brand new pass", "confirm": "brand new pass"})
    client.post("/logout")
    assert client.post("/login", data={"email": "pm@example.com", "password": "brand new pass"}).status_code == 302


def test_one_address_trying_many_accounts_is_paused(anon):
    codes = [_wrong(anon, email=f"guess{i}@example.com", ip="9.9.9.9") for i in range(21)]
    assert codes[:20] == [401] * 20 and codes[20] == 429
    assert _wrong(anon, email="guess0@example.com", ip="8.8.8.8") == 401   # other visitors still can


def test_pause_message_in_spanish(anon):
    anon.get("/language/es")
    for _ in range(5):
        _wrong(anon)
    r = anon.post("/login", data={"email": "pm@example.com", "password": "x"}, environ_base={"REMOTE_ADDR": "1.1.1.1"})
    assert r.status_code == 429 and "Demasiadas contraseñas incorrectas" in r.get_data(as_text=True)


# ---- Claude cost per account ----

def _fake_claude(monkeypatch, model="claude-sonnet-5-5", tokens_in=1200, tokens_out=800, text="Talk to them."):
    from types import SimpleNamespace as NS
    from app import claude_client
    reply = NS(model=model, stop_reason="end_turn", content=[NS(type="text", text=text)],
               usage=NS(input_tokens=tokens_in, output_tokens=tokens_out,
                        cache_creation_input_tokens=0, cache_read_input_tokens=0))
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")
    monkeypatch.setattr(claude_client.anthropic, "Anthropic",
                        lambda: NS(beta=NS(messages=NS(create=lambda **kw: reply))))


def test_call_cost_uses_list_prices():
    from types import SimpleNamespace as NS
    from app.claude_client import call_cost
    assert call_cost("claude-sonnet-5-5", NS(input_tokens=1_000_000, output_tokens=0)) == 2.0
    assert call_cost("claude-opus-5-5", NS(input_tokens=0, output_tokens=1_000_000)) == 20.0
    cached = NS(input_tokens=0, output_tokens=0, cache_read_input_tokens=1_000_000, cache_creation_input_tokens=1_000_000)
    assert call_cost("claude-opus-5-5", cached) == pytest.approx(0.20 + 5.00)


def test_each_answer_is_saved_against_the_account(client, monkeypatch):
    from app.models import ClaudeCall
    _fake_claude(monkeypatch)
    client.post("/resources", data={"form": "ask", "question": "How do I handle a late reviewer?"})
    with client.application.app_context():
        call = ClaudeCall.query.one()
        assert call.user_id == 1 and call.kind == "questions" and call.model == "claude-sonnet-5-5"
        assert (call.input_tokens, call.output_tokens) == (1200, 800)
        assert call.cost_usd == pytest.approx(0.0104)


def test_generated_plans_are_saved_as_plans(client, monkeypatch):
    import json
    from app.models import ClaudeCall
    plan = {"milestones": [{"name": "M", "owner": "PM", "start_offset_days": 0, "duration_days": 1, "tasks": []}]}
    _fake_claude(monkeypatch, model="claude-opus-5-5", tokens_in=2000, tokens_out=3000, text=json.dumps(plan))
    r = client.post("/plans/generate", json={"description": "A small website project for a bakery, launched in six weeks.",
                                             "start": "2027-01-04"})
    assert r.status_code == 200
    with client.application.app_context():
        call = ClaudeCall.query.one()
        assert call.kind == "plans" and call.cost_usd == pytest.approx(0.068)


def test_costs_page_is_owner_only(tmp_path, monkeypatch):
    app = _make_app(tmp_path, ADMIN_EMAILS="Owner@Example.com")
    owner, customer = app.test_client(), app.test_client()
    _signup(owner, email="owner@example.com")
    _signup(customer, email="pm@example.com", plan="pro")
    _fake_claude(monkeypatch)
    for _ in range(2):
        customer.post("/resources", data={"form": "ask", "question": "How do I handle a late reviewer?"})
    assert customer.get("/admin/claude-costs").status_code == 404
    assert "Claude costs" not in customer.get("/plans").get_data(as_text=True)
    assert app.test_client().get("/admin/claude-costs").status_code == 404   # logged out
    html = owner.get("/admin/claude-costs").get_data(as_text=True)
    assert "Claude costs" in owner.get("/plans").get_data(as_text=True)
    assert "pm@example.com" in html and "$0.02" in html and "$4.99" in html and ">2<" in html


# ---- More than one project per account -------------------------------------------------
def _project_ids(app, email="pm@example.com"):
    from app.models import Project
    with app.app_context():
        user = User.query.filter_by(email=email).first()
        return [p.id for p in Project.query.filter_by(user_id=user.id).order_by(Project.id)]


def test_first_project_is_made_for_you(client):
    html = client.get("/plans").get_data(as_text=True)
    assert "My project" in html and "Manage projects" in html
    assert len(_project_ids(client.application)) == 1


def test_each_project_keeps_its_own_data(client):
    client.post("/plans/add")
    client.patch("/plans/1", json={"field": "name", "value": "Bakery website"})
    client.post("/risks", data={"form": "add", "title": "Oven supplier late", "impact": 3})
    client.post("/finance/roi", data={"rate_owner": "Developer", "rate_value": "500"})
    r = client.post("/projects/new", data={"name": "Office move"})
    assert r.headers["Location"].endswith("/plans")
    first, second = _project_ids(client.application)
    html = client.get("/plans").get_data(as_text=True)
    assert "Bakery website" not in html and "Office move" in html
    assert "Oven supplier late" not in client.get("/risks").get_data(as_text=True)
    client.post("/finance/roi", data={"rate_owner": "Developer", "rate_value": "300"})  # same owner, other project
    client.post("/plans/add")
    # Rows of the other project can't be reached by their id while this one is open.
    assert client.patch("/plans/1", json={"field": "name", "value": "x"}).status_code == 404
    client.post("/projects/open", data={"project_id": first, "next": "/risks"})
    assert "Oven supplier late" in client.get("/risks").get_data(as_text=True)
    assert "Bakery website" in client.get("/plans").get_data(as_text=True)
    from app.models import OwnerRate
    with client.application.app_context():
        assert sorted(r.daily_rate for r in OwnerRate.query.all()) == [300, 500]


def test_open_goes_back_to_the_same_page(client):
    client.post("/projects/new", data={"name": "Second"})
    first = _project_ids(client.application)[0]
    r = client.post("/projects/open", data={"project_id": first, "next": "/finance"})
    assert r.headers["Location"].endswith("/finance")
    r = client.post("/projects/open", data={"project_id": first, "next": "https://evil.example"})
    assert r.headers["Location"].endswith("/plans")


def test_project_limits_follow_the_plan(tmp_path):
    app = _make_app(tmp_path)
    free = app.test_client()
    _signup(free, plan="free")
    free.get("/plans")
    html = free.post("/projects/new", data={"name": "Two"}, follow_redirects=True).get_data(as_text=True)
    assert "includes 1 project" in html and len(_project_ids(app)) == 1
    _set_plan(app, "pm@example.com", "pro")
    for n in range(6):
        free.post("/projects/new", data={"name": f"P{n}"})
    assert len(_project_ids(app)) == 5


def test_rename_and_delete_projects(client):
    client.post("/plans/add")
    client.post("/projects/new", data={"name": "Throwaway"})
    first, second = _project_ids(client.application)
    client.post("/plans/add")
    client.post("/plans/baseline")
    client.post("/resources", data={"form": "stakeholder", "name": "CFO", "power": 9, "interest": 8})
    client.post(f"/projects/{first}/rename", data={"name": "  Main   project "})
    client.post(f"/projects/{second}/delete")
    from app.models import Baseline, BaselineItem, Project, Stakeholder
    with client.application.app_context():
        assert [p.name for p in Project.query.all()] == ["Main project"]
        assert WorkItem.query.count() == 1 and Stakeholder.query.count() == 0
        assert Baseline.query.count() == 0 and BaselineItem.query.count() == 0
    assert "Main project" in client.get("/plans").get_data(as_text=True)   # the deleted one was open
    client.post(f"/projects/{first}/delete")                                # the only one stays
    assert len(_project_ids(client.application)) == 1


def test_projects_are_private(tmp_path):
    app = _make_app(tmp_path)
    ana, luis = app.test_client(), app.test_client()
    _signup(ana, email="ana@example.com")
    _signup(luis, email="luis@example.com")
    ana.get("/plans")
    ana_project = _project_ids(app, "ana@example.com")[0]
    assert luis.post("/projects/open", data={"project_id": ana_project}).status_code == 404
    assert luis.post(f"/projects/{ana_project}/rename", data={"name": "x"}).status_code == 404
    assert luis.post(f"/projects/{ana_project}/delete").status_code == 404


def test_data_from_before_projects_moves_into_the_first_one(client):
    from app.models import db
    with client.application.app_context():
        db.session.add(WorkItem(user_id=1, level="milestone", name="Saved last year"))
        db.session.commit()
    assert "Saved last year" in client.get("/plans").get_data(as_text=True)
    client.post("/projects/new", data={"name": "Fresh"})
    assert "Saved last year" not in client.get("/plans").get_data(as_text=True)


# ---- Editing Issues, Risks and Stakeholders ------------------------------------------
def test_edit_risk_cells(client):
    client.post("/risks", data={"form": "add", "title": "Supplier late", "probability": 2, "impact": 3})
    r = client.patch("/register/1", json={"field": "probability", "value": "5"})
    assert r.status_code == 200 and r.get_json()["score"] == 15
    assert client.patch("/register/1", json={"field": "impact", "value": "4"}).get_json()["score"] == 20
    assert client.patch("/register/1", json={"field": "title", "value": "  Supplier very late "}).get_json()["title"] == "Supplier very late"
    assert client.patch("/register/1", json={"field": "title", "value": "  "}).get_json()["title"] == "Supplier very late"
    client.patch("/register/1", json={"field": "owner", "value": "Ana"})
    client.patch("/register/1", json={"field": "description", "value": "Parts ship from abroad"})
    client.patch("/register/1", json={"field": "response", "value": "Find a second supplier"})
    assert client.patch("/register/1", json={"field": "status", "value": "Closed"}).get_json()["status"] == "Closed"
    html = client.get("/risks").get_data(as_text=True)
    for text in ["Supplier very late", "Ana", "Parts ship from abroad", "Find a second supplier", ">20<"]:
        assert text in html
    # Bad values are refused and nothing changes.
    assert client.patch("/register/1", json={"field": "impact", "value": "9"}).status_code == 400
    assert client.patch("/register/1", json={"field": "status", "value": "Done"}).status_code == 400
    assert client.patch("/register/1", json={"field": "kind", "value": "issue"}).status_code == 400
    assert client.patch("/register/1", json={"field": "impact", "value": ""}).get_json()["score"] is None


def test_issues_have_no_probability(client):
    client.post("/issues", data={"form": "add", "title": "Server down", "impact": 4})
    assert client.patch("/register/1", json={"field": "probability", "value": "3"}).status_code == 400
    assert client.patch("/register/1", json={"field": "impact", "value": "5"}).get_json()["score"] == 5


def test_edit_and_delete_stakeholders(client):
    client.post("/resources", data={"form": "stakeholder", "name": "CFO", "power": 9, "interest": 8})
    r = client.patch("/stakeholders/1", json={"field": "interest", "value": "2"})
    assert r.get_json()["quadrant"] == "Keep satisfied"
    assert client.patch("/stakeholders/1", json={"field": "power", "value": "3"}).get_json()["quadrant"] == "Monitor"
    assert client.patch("/stakeholders/1", json={"field": "power", "value": "11"}).status_code == 400
    assert client.patch("/stakeholders/1", json={"field": "power", "value": ""}).status_code == 400
    client.patch("/stakeholders/1", json={"field": "name", "value": "Maria (CFO)"})
    client.patch("/stakeholders/1", json={"field": "role", "value": "Finance"})
    html = client.get("/resources").get_data(as_text=True)
    assert "Maria (CFO)" in html and "Finance" in html and "Stakeholder list" in html
    client.post("/stakeholders/1/delete")
    assert "Maria (CFO)" not in client.get("/resources").get_data(as_text=True)


def test_cannot_edit_other_peoples_registers(tmp_path):
    app = _make_app(tmp_path)
    ana, luis = app.test_client(), app.test_client()
    _signup(ana, email="ana@example.com")
    _signup(luis, email="luis@example.com")
    ana.post("/risks", data={"form": "add", "title": "Ana's risk", "impact": 3})
    ana.post("/resources", data={"form": "stakeholder", "name": "Ana's CFO", "power": 9, "interest": 8})
    assert luis.patch("/register/1", json={"field": "title", "value": "x"}).status_code == 404
    assert luis.patch("/stakeholders/1", json={"field": "name", "value": "x"}).status_code == 404
    assert luis.post("/stakeholders/1/delete").status_code == 404
    # Nor from another project of the same account.
    ana.post("/projects/new", data={"name": "Second"})
    assert ana.patch("/register/1", json={"field": "title", "value": "x"}).status_code == 404
    assert ana.patch("/stakeholders/1", json={"field": "name", "value": "x"}).status_code == 404


@pytest.mark.parametrize("path", ["/issues", "/risks", "/resources"])
def test_edit_script_loads_in_the_page_body(client, path):
    html = client.get(path).get_data(as_text=True)
    title = html[html.index("<title>"):html.index("</title>")]
    assert "<script" not in title and "sheet.js" in html.split("<body>", 1)[1]


# ---- Search engines ---------------------------------------------------------------------
def test_home_page_seo(tmp_path):
    import json, re
    c = _make_app(tmp_path, SITE_URL="https://pm.example.com").test_client()
    html = c.get("/").get_data(as_text=True)
    assert "<title>Caicem PM · Project Management Software with AI</title>" in html
    assert '<meta name="robots" content="index, follow">' in html
    assert '<meta name="description" content="Plan projects' in html
    assert '<link rel="canonical" href="https://pm.example.com/">' in html
    assert 'hreflang="es" href="https://pm.example.com/?lang=es"' in html
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
    assert data["name"] == "Caicem PM" and [o["price"] for o in data["offers"]] == ["0", "4.99", "9.99"]
    # The Spanish Home page has its own address for search engines.
    es = c.get("/?lang=es").get_data(as_text=True)
    assert 'lang="es"' in es and "Software de gestión de proyectos con IA" in es
    assert '<link rel="canonical" href="https://pm.example.com/?lang=es">' in es
    assert 'lang="en"' in c.get("/").get_data(as_text=True)   # ?lang doesn't change the visitor's choice


def test_private_pages_stay_out_of_search(client):
    for path in ["/plans", "/risks", "/projects", "/account/plan"]:
        assert '<meta name="robots" content="noindex, nofollow">' in client.get(path).get_data(as_text=True)


def test_robots_and_sitemap(anon):
    robots = anon.get("/robots.txt")
    assert robots.status_code == 200 and "Disallow: /plans" in robots.get_data(as_text=True)
    assert "Sitemap: http://localhost/sitemap.xml" in robots.get_data(as_text=True)
    sitemap = anon.get("/sitemap.xml")
    assert sitemap.mimetype == "application/xml"
    assert "<loc>http://localhost/?lang=es</loc>" in sitemap.get_data(as_text=True)
    assert anon.get("/static/favicon.svg").status_code == 200


def test_new_button_labels(client):
    assert "Ask the People Coach" in client.get("/resources").get_data(as_text=True)
    issues, risks = client.get("/issues").get_data(as_text=True), client.get("/risks").get_data(as_text=True)
    assert "Issue Management" in issues and "Analyze" in issues and "Claude guided" not in issues
    assert "Risk Management" in risks and "Analyze" in risks


# ---- Live site settings -------------------------------------------------------------------
def test_database_url_from_render(monkeypatch):
    from app import database_url
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_url() == "sqlite:///caicem.db"
    monkeypatch.setenv("DATABASE_URL", "postgres://u:p@host:5432/caicem")
    assert database_url() == "postgresql+psycopg://u:p@host:5432/caicem"
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@host/caicem")
    assert database_url() == "postgresql+psycopg://u:p@host/caicem"


def test_live_site_refuses_the_dev_secret_key(tmp_path, monkeypatch):
    monkeypatch.delenv("FLASK_SECRET_KEY", raising=False)
    monkeypatch.setenv("CAICEM_HTTPS", "1")
    with pytest.raises(RuntimeError, match="FLASK_SECRET_KEY"):
        _make_app(tmp_path)
    monkeypatch.setenv("FLASK_SECRET_KEY", "a-long-random-value-for-tests")
    assert _make_app(tmp_path).config["SESSION_COOKIE_SECURE"] is True


def test_health_check(anon):
    r = anon.get("/healthz")
    assert r.status_code == 200 and r.get_json() == {"ok": True}


def test_real_visitor_address_behind_render(tmp_path, monkeypatch):
    """Behind Render's proxy, the wrong-password limit must count each visitor's own address."""
    from app.auth import _client_ip
    monkeypatch.setenv("TRUST_PROXY", "1")
    app = _make_app(tmp_path)
    seen = {}

    @app.get("/_ip")
    def _ip():
        from flask import request
        seen["ip"], seen["scheme"] = _client_ip(), request.scheme
        return "ok"

    app.test_client().get("/_ip", headers={"X-Forwarded-For": "203.0.113.7", "X-Forwarded-Proto": "https"},
                          environ_base={"REMOTE_ADDR": "10.0.0.1"})
    assert seen == {"ip": "203.0.113.7", "scheme": "https"}


# ---- Privacy Policy and Terms of Service --------------------------------------------------
@pytest.mark.parametrize("path,heading", [("/privacy", "Privacy Policy"), ("/terms", "Terms of Service")])
def test_legal_pages_are_public_in_both_languages(anon, path, heading):
    r = anon.get(path)
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and f"<h1>{heading}</h1>" in html
    assert "Caribbean Integrity Management Corp" in html and "support@caicem.com" in html
    assert '<meta name="robots" content="index, follow">' in html
    es = anon.get(path + "?lang=es").get_data(as_text=True)
    assert ("Política de privacidad" if path == "/privacy" else "Términos del servicio") in es
    assert "la versión en inglés" in es


def test_legal_links_everywhere(anon, client):
    home = anon.get("/").get_data(as_text=True)
    assert 'href="/privacy"' in home and 'href="/terms"' in home          # footer
    signup = anon.get("/signup").get_data(as_text=True)
    assert "By creating an account you agree to the" in signup and 'href="/terms"' in signup
    assert "<loc>http://localhost/privacy</loc>" in anon.get("/sitemap.xml").get_data(as_text=True)


def test_privacy_policy_names_every_company_we_send_data_to(anon):
    html = anon.get("/privacy").get_data(as_text=True)
    for company in ["Render", "Anthropic", "Stripe", "Google"]:
        assert company in html
    assert "Limited Use" in html   # Google's sign-in review looks for this



# ---- Phones -------------------------------------------------------------------------------
def test_phone_header_tab_bar_and_menu(client, anon):
    html = client.get("/plans").get_data(as_text=True)
    assert 'viewport-fit=cover' in html                                  # uses the whole iPhone screen
    assert 'class="main-nav"' in html and html.count('class="tab-icon"') == 5   # bottom tab bar on phones
    assert '<span class="tab-short">Plans</span>' in html
    assert 'class="menu-toggle"' in html and 'id="account-menu"' in html   # Menu button opens the account part
    assert 'aria-controls="account-menu"' in html
    es = client.get("/plans?lang=es").get_data(as_text=True)
    assert "Menú" in es and '<span class="tab-short">Planes</span>' in es
    # Logged out: no menu, just Log in.
    out = anon.get("/").get_data(as_text=True)
    assert 'class="menu-toggle"' not in out and 'class="login-link"' in out


def test_spreadsheets_keep_the_name_column_on_phones(client):
    assert 'class="sticky-col"' in client.get("/plans").get_data(as_text=True)
    assert 'class="sticky-col"' in client.get("/issues").get_data(as_text=True)


# ---- Installable app (PWA) ----------------------------------------------------------------
def _png_size(path):
    import struct
    with open(path, "rb") as f:
        head = f.read(24)
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", head[16:24])


def test_app_manifest_in_both_languages(anon):
    import json
    r = anon.get("/manifest.webmanifest")
    assert r.status_code == 200 and r.mimetype == "application/manifest+json"
    m = json.loads(r.get_data(as_text=True))
    assert m["name"] == "Caicem PM" and m["display"] == "standalone" and m["start_url"] == "/plans"
    assert m["lang"] == "en-US" and "Integrity" in m["description"]
    assert m["background_color"] == m["theme_color"] == "#26202f"
    purposes = {i["purpose"] for i in m["icons"]}
    assert purposes == {"any", "maskable"} and {"192x192", "512x512"} <= {i["sizes"] for i in m["icons"]}
    es = json.loads(anon.get("/manifest.webmanifest?lang=es").get_data(as_text=True))
    assert es["lang"] == "es-PR" and "Integridad" in es["description"]
    assert [s["name"] for s in es["shortcuts"]] == ["Planes de proyecto", "Problemas", "Riesgos"]


def test_app_icons_and_iphone_splash_screens_exist(anon):
    import os
    from app.pwa import SPLASH_SIZES, splash_file
    static = os.path.join(os.path.dirname(os.path.dirname(__file__)), "app", "static")
    for name, size in [("icon-192.png", 192), ("icon-512.png", 512), ("icon-maskable-512.png", 512),
                       ("apple-touch-icon.png", 180)]:
        assert _png_size(os.path.join(static, "app", name)) == (size, size)
    for w, h, r in SPLASH_SIZES:
        assert _png_size(os.path.join(static, splash_file(w, h, r))) == (w * r, h * r)
    html = anon.get("/").get_data(as_text=True)
    assert '<link rel="manifest" href="/manifest.webmanifest?lang=en">' in html
    assert 'rel="apple-touch-icon" href="/static/app/apple-touch-icon.png"' in html
    assert html.count('rel="apple-touch-startup-image"') == len(SPLASH_SIZES)
    assert 'name="apple-mobile-web-app-capable" content="yes"' in html


def test_service_worker_only_handles_the_offline_page(anon):
    r = anon.get("/sw.js")
    js = r.get_data(as_text=True)
    assert r.status_code == 200 and r.mimetype == "application/javascript"
    assert r.headers["Cache-Control"] == "no-cache" and r.headers["Service-Worker-Allowed"] == "/"
    assert 'const OFFLINE = "/offline";' in js and 'request.mode !== "navigate"' in js
    assert js.count("cache.add(") == 1          # it stores the offline page and nothing else
    assert 'navigator.serviceWorker.register("/sw.js")' in anon.get("/").get_data(as_text=True)


def test_offline_page_has_both_languages(anon, client):
    html = anon.get("/offline").get_data(as_text=True)
    assert "You&#39;re offline" in html and "Estás sin conexión" in html and "Intentar de nuevo" in html
    assert 'noindex' in html and 'localStorage.getItem("caicem-lang")' in html
    assert 'lang="es" hidden' in html                        # English shows first for English visitors
    assert 'lang="en" hidden' in anon.get("/offline?lang=es").get_data(as_text=True)
    # Pages remember the language on the phone, for the offline page.
    assert 'localStorage.setItem("caicem-lang", "es")' in client.get("/plans?lang=es").get_data(as_text=True)


def test_install_the_app_offer(client):
    html = client.get("/plans").get_data(as_text=True)
    assert 'data-install hidden>Install the app</button>' in html         # in the phone menu
    assert '<p class="install-app" hidden>' in html                       # in the footer
    assert 'id="install-help"' in html and "Add to Home Screen" in html  # iPhone steps
    es = client.get("/plans?lang=es").get_data(as_text=True)
    assert "Instalar la app" in es and "Agregar a pantalla de inicio" in es


def test_new_plan_rows_are_named_in_the_visitors_language(client):
    client.post("/plans/add")
    client.get("/language/es")
    client.post("/plans/add")
    client.post("/plans/add", data={"parent_id": "2"})
    client.post("/plans/add", data={"parent_id": "3"})
    html = client.get("/plans").get_data(as_text=True)
    assert 'value="New milestone"' in html
    assert 'value="Nuevo Logro Mayor"' in html and 'value="Nueva Tarea"' in html
    assert 'value="Nueva Subtarea"' in html
    assert "Progreso General" in html and "En Riesgo" in html and "En Planes" in html


def test_plan_rows_delete_without_asking(client):
    client.post("/plans/add")
    html = client.get("/plans").get_data(as_text=True)
    assert "confirm(" not in html and "Where it should be today" not in html
    assert "At Risk" in html and "In Plans" in html and "On track or Completed" in html
    assert client.post("/plans/1/delete").status_code == 302
    assert 'data-id="' not in client.get("/plans").get_data(as_text=True)


def test_finance_efficiency_scale_shows_before_numbers(client):
    html = client.get("/finance").get_data(as_text=True)
    assert "over budget &lt; 1 &gt; under budget" in html
    assert "behind schedule &lt; 1 &gt; ahead of schedule" in html
    client.get("/language/es")
    html = client.get("/finance").get_data(as_text=True)
    assert "sobre el presupuesto &lt; 1 &gt; debajo del presupuesto" in html
    assert "atrasado en el itinerario &lt; 1 &gt; adelantado en el itinerario" in html
    assert "Eficiencia del itinerario (SPI)" in html and "3 · Datos del ritmo de gastos" in html


def test_finance_efficiency_scale_shows_with_numbers(client):
    client.post("/plans/add")
    for field, value in [("owner", "Ana"), ("start", (date.today() - timedelta(days=10)).isoformat()),
                         ("finish", (date.today() + timedelta(days=10)).isoformat()), ("percent_complete", 50)]:
        client.patch("/plans/1", json={"field": field, "value": value})
    client.post("/finance/roi", data={"rate_owner": "Ana", "rate_value": "100"})
    client.post("/finance/expenses", data={"description": "Invoice", "amount": "500",
                                           "spent_on": date.today().isoformat()})
    html = client.get("/finance").get_data(as_text=True)
    assert "spent earns" in html and "work is" in html
    assert "over budget &lt; 1 &gt; under budget" in html
    assert "behind schedule &lt; 1 &gt; ahead of schedule" in html


def test_resources_wording_and_no_question_counter(client):
    html = client.get("/resources").get_data(as_text=True)
    assert "↑ high power. → high interest." in html and "questions left" not in html
    assert "questions left" not in client.get("/issues").get_data(as_text=True)
    assert "plans left this month" not in client.get("/plans").get_data(as_text=True)
    client.post("/resources", data={"form": "stakeholder", "name": "CFO", "power": 9, "interest": 8})
    client.get("/language/es")
    html = client.get("/resources").get_data(as_text=True)
    assert "↑ alto poder. → mucho interés." in html and "Añadir Recurso" in html
    assert "Manejar de cerca" in html and "preguntas este mes" not in html
    assert "Lista de Recursos" in html and "Matriz de interesados" in html


def test_issues_and_risks_wording(client):
    for path in ["/issues", "/risks"]:
        assert ">Analyze</button>" in client.get(path).get_data(as_text=True)
    client.get("/language/es")
    issues = client.get("/issues").get_data(as_text=True)
    risks = client.get("/risks").get_data(as_text=True)
    assert "Manejo de Problemas" in issues and ">Analizar</button>" in issues
    assert "Manejo de Riesgos" in risks and "con el Manejo de Riesgos" in risks
    assert "Lluvia de ideas" not in issues + risks and "Gestión" not in issues + risks
