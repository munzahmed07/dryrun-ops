import pytest
from test_app import action, client, op, rev


def post(text, **kwargs):
    return client.post("/plans", headers=op, json=dict(text=text, **kwargs))


def rows():
    return {r["id"]: r for r in client.get("/customers", headers=rev).json()}


@pytest.mark.parametrize(
    "text,field,value",
    [
        ("Flag customers inactive for 18 months", "flagged", True),
        ("Reactivate customers inactive for 12 months", "archived", False),
        ("Categorize customers inactive for 24 months as VIP", "category", "vip"),
        ("Archive customers inactive for 36 months", "archived", True),
    ],
)
def test_roundtrip(text, field, value):
    before = rows()
    assert len(before) == 300
    p = post(text).json()
    assert p["status"] == "pending" and rows() == before
    assert action(p).json()["status"] == "applied"
    after = rows()
    assert {i for i in before if before[i] != after[i]} == {r["id"] for r in p["rows"]}
    assert all(after[r["id"]][field] == value for r in p["rows"])
    assert action(p, "rollback").json()["verified"]
    restored = rows()
    assert all(
        restored[r["id"]] == {**r, "version": r["version"] + 2} for r in p["rows"]
    )


def test_clarify_once():
    d = post("Archive inactive customers").json()
    assert d["status"] == "clarify"
    assert post("12 months and delete", draft=d["draft"]).status_code == 422
    assert post("12 months", draft=d["draft"]).json()["plan"]["months"] == 12
    assert post("12 months", draft=d["draft"]).status_code == 409


def test_stale_reversal():
    p = post("Flag customers inactive for 30 months").json()
    action(p)
    q = post("Archive customers inactive for 30 months").json()
    action(q)
    assert action(p, "rollback").status_code == 409
    action(q, "rollback")
    # Restore seeded flags for repeat runs in this disposable test database.
    from core import db
    from main import Customer
    from sqlalchemy.orm import Session

    with Session(db) as s:
        for row in p["rows"]:
            s.get(Customer, row["id"]).flagged = False
        s.commit()


@pytest.mark.parametrize(
    "text",
    [
        "Archive inactive customers from Hyderabad for 4 months",
        "Archive customers inactive for 1.5 months",
        "Archive VIP customers inactive for 12 months",
        "Flag and archive customers inactive for 12 months",
        "Don't archive inactive customers for 12 months",
    ],
)
def test_scope(text):
    assert post(text).status_code == 422


@pytest.mark.parametrize(
    "text",
    [
        "Find inactive customers who haven't purchased in 12 months",
        "No archive for customers inactive for 12 months",
        "Archive two inactive customers for 24 months",
    ],
)
def test_no_implicit_archive(text):
    assert post(text).status_code == 422


def test_summary_and_model_validation(monkeypatch):
    import main
    import planner

    monkeypatch.setenv("MODEL", "simulated")
    monkeypatch.setattr(
        planner, "call_model", lambda i, t, s: s(operation="flag", months=24)
    )
    monkeypatch.setattr(
        main, "call_model", lambda i, t, s: s(summary="Flag for review if approved.")
    )
    result = post("Flag customers inactive for two years").json()
    assert result["explanation"] == "Flag for review if approved."
    assert result["status"] == "pending"
    assert post("Archive customers inactive for two years").status_code == 422
    assert post("Flag customers inactive for one year").status_code == 422


def test_local_structured_retry(monkeypatch):
    import core
    from pydantic import BaseModel
    from typing import Literal

    class Example(BaseModel):
        action: Literal["lookup", "deny"]

    monkeypatch.setenv("MODEL_BASE", "http://127.0.0.1:11434/v1")
    monkeypatch.setenv("MODEL", "qwen3:1.7b")
    paths = []

    def fake(url, **kwargs):
        paths.append(url)
        if url.endswith("/api/chat"):
            assert kwargs["json"]["format"]["properties"]["action"]["enum"] == [
                "lookup",
                "deny",
            ]
            data = {"message": {"content": '{"action":"lookup"}'}}
        else:
            data = {"choices": [{"message": {"content": "No tool call"}}]}
        return core.httpx.Response(
            200, request=core.httpx.Request("POST", url), json=data
        )

    monkeypatch.setattr(core.httpx, "post", fake)
    assert core.call_model("Choose", "hours", Example).action == "lookup"
    assert len(paths) == 2 and paths[-1] == "http://127.0.0.1:11434/api/chat"
