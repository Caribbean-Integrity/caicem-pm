import pytest

from app import create_app
from app.evm import calculate_evm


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


@pytest.mark.parametrize("path", ["/", "/tasks", "/finance", "/resources", "/issues", "/risks"])
def test_pages_load(client, path):
    assert client.get(path).status_code == 200


def test_task_hierarchy(client):
    client.post("/tasks", data={"level": "milestone", "name": "Design done"})
    client.post("/tasks", data={"level": "task", "parent_id": "1", "name": "Wireframes"})
    client.post("/tasks", data={"level": "subtask", "parent_id": "2", "name": "Home page"})
    html = client.get("/tasks").get_data(as_text=True)
    assert html.index("Design done") < html.index("Wireframes") < html.index("Home page")


def test_finance_flow(client):
    client.post("/finance", data={"bac": 1000, "pv": 500, "ev": 400, "ac": 500})
    assert "0.8" in client.get("/finance").get_data(as_text=True)


def test_risk_register(client):
    client.post("/risks", data={"form": "add", "title": "Vendor late", "probability": 4, "impact": 5})
    assert "Vendor late" in client.get("/risks").get_data(as_text=True)


def test_stakeholder_grid(client):
    client.post("/resources", data={"form": "stakeholder", "name": "CFO", "power": 9, "interest": 8})
    assert "CFO" in client.get("/resources").get_data(as_text=True)
