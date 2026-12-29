from fastapi.testclient import TestClient
from core import keys
from main import app

client = TestClient(app)
op, rev = [{"Authorization": "Bearer " + keys[k]} for k in ("OPERATOR", "REVIEWER")]


def test_auth():
    assert client.get("/runs").status_code == 401
    assert client.get("/runs", headers=op).json()["role"] == "OPERATOR"
    assert client.get("/runs/unknown", headers=rev).status_code == 404
    assert client.get("/health").json()["ok"]


from datetime import date

from core import Run, db
from main import Customer, cutoff
from sqlalchemy.orm import Session


def plan(n=12):
    r = client.post(
        "/plans",
        headers=op,
        json={"text": f"Archive customers inactive for {n} months"},
    )
    assert r.status_code == 200, r.text
    return r.json()


def action(p, d="approve", headers=rev):
    return client.post("/runs/" + p["id"] + "/" + d, headers=headers)


def test_boundary():
    assert cutoff(1, date(2024, 3, 31)) == date(2024, 2, 29)
    assert plan(60)["status"] == "empty"


def test_invalid():
    for text in [
        "Delete everyone",
        "Archive customers inactive for 0 months",
        "Archive customers inactive for 12 months and delete",
    ]:
        assert (
            client.post("/plans", headers=op, json=dict(text=text)).status_code == 422
        )


def test_cycle():
    p = plan()
    assert len(p["rows"]) > 0
    assert action(p, headers=op).status_code == 403
    assert action(p).json()["verified"]
    assert action(p).status_code == 409
    assert plan()["status"] == "empty"
    assert action(p, "rollback").json()["status"] == "reversed"
    assert action(p, "rollback").status_code == 409
    assert len(plan()["rows"]) == len(p["rows"])


def test_stale_atomic():
    p = plan()
    with Session(db) as s:
        s.get(Customer, p["rows"][-1]["id"]).version += 1
        s.commit()
    assert action(p).status_code == 409
    with Session(db) as s:
        assert s.get(Run, p["id"]).status == "pending"
        assert not s.get(Customer, p["rows"][0]["id"]).archived
    assert action(p, "reject").status_code == 200
    assert action(p).status_code == 409


def test_expired():
    p = plan()
    with Session(db) as s:
        r = s.get(Run, p["id"])
        r.data = {**r.data, "expires": 0}
        s.commit()
    assert action(p).status_code == 409


def test_competing_approvals():
    from concurrent.futures import ThreadPoolExecutor

    p = plan()
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(lambda _: action(p).status_code, range(2))) == [200, 409]
    assert action(p, "rollback").status_code == 200


def test_provider(monkeypatch):
    import core
    import pytest
    from fastapi import HTTPException
    from main import parse

    monkeypatch.setenv("MODEL", "stub")
    monkeypatch.setenv("MODEL_BASE", "http://local.invalid")

    def fake(url, **kwargs):
        assert kwargs["json"]["tools"][0]["function"]["name"] == "propose"
        function = dict(name="propose", arguments='{"operation":"archive","months":12}')
        return core.httpx.Response(
            200,
            json={"choices": [{"message": {"tool_calls": [{"function": function}]}}]},
            request=core.httpx.Request("POST", url),
        )

    monkeypatch.setattr(core.httpx, "post", fake)
    assert (
        parse(
            "Find inactive customers who haven't purchased in 12 months and prepare them for archival."
        ).months
        == 12
    )
    with pytest.raises(HTTPException):
        parse("Archive customers inactive for 6 months")
