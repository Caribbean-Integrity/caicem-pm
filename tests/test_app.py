from datetime import date

import pytest

from app import create_app
from app.evm import calculate_evm
from app.models import WorkItem


@pytest.fixture
def client(tmp_path):
    app = create_app({"TESTING": True,
                      "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/test.db"})
    return app.test_client()


def test_evm_math():
    r = calculate_evm(bac=1000, pv=500, ev=400, ac=500)
    assert r["CPI (Cost Performance Index)"] == 0.8
    assert r["SPI (Schedule Performance Index)"] == 0.8
    assert r["EAC (Estimate at Completion)"] == 1250
    assert r["CV (Cost Variance)"] == -100


def test_evm_zero_safe():
    r = calculate_evm(bac=0, pv=0, ev=0, ac=0)
    assert r["CPI (Cost Performance Index)"] is None


@pytest.mark.parametrize("path", ["/", "/plans", "/finance", "/resources", "/issues", "/risks"])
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


def test_finance_flow(client):
    client.post("/finance", data={"bac": 1000, "pv": 500, "ev": 400, "ac": 500})
    assert "0.8" in client.get("/finance").get_data(as_text=True)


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
