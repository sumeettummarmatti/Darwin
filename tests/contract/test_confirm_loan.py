"""Finance confirms the loan left at exit, but the figure comes from the pay runs, not from what the browser sends."""
from apps.api import server
from tests.workflows.test_loan_at_exit import _cleared_with_loan


def test_a_typed_figure_is_replaced_by_the_real_one(client, login_as):
    k = server.K()
    case = _cleared_with_loan(k)
    login_as("USR-104")
    item = next(i for i in client.get("/api/queue").json() if i["run_id"] == case["run_id"] and i["packet"].get("task") == "confirm_loan")
    assert "₹30,000" in item["question"]
    r = client.post(f"/api/queue/{item['id']}/decide", json={"decision": "submit", "context_hash": item["context_hash"], "values": {"loan_left": 1}})
    assert r.status_code == 200, r.text
    assert k.orchestrator.steps(case["run_id"])["confirm_loan"]["outputs"]["loan_left"] == 30000
