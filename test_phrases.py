import main
import planner
import pytest
from test_app import client, op


@pytest.mark.parametrize(
    "text,months",
    [
        ("Archive customers inactive for 6 months", 6),
        (
            "Can you please archive all customers who haven't bought anything in the past year?",
            12,
        ),
        (
            "Identify customers who haven't made a purchase in the last 18 months and prepare them for archival.",
            18,
        ),
        ("Archive customers who haven’t purchased anything in the last 12 months.", 12),
        ("Archive customers inactive for two years", 24),
    ],
)
def test_phrases(monkeypatch, text, months):
    monkeypatch.setenv("MODEL", "stub")

    def model(instructions, prompt, schema):
        assert prompt == text
        return schema(operation="archive", months=months)

    monkeypatch.setattr(planner, "call_model", model)
    monkeypatch.setattr(main, "call_model", lambda i, p, s: s(summary="Preview only"))
    r = client.post("/plans", headers=op, json=dict(text=text))
    assert r.status_code == 200, r.text
    assert r.json()["plan"]["months"] == months
    assert r.json()["status"] == "pending"
    assert any(t["step"] == "Model proposal" for t in r.json()["trace"])


@pytest.mark.parametrize(
    "text",
    [
        "Archive inactive customers.",
        "Archive customers inactive for 6 years",
        "Do not archive customers inactive for 12 months",
        "Archive customers inactive for 6 or 12 months",
        "Archive customers inactive for 12 months and delete them",
    ],
)
def test_stop(monkeypatch, text):
    monkeypatch.setenv("MODEL", "stub")
    monkeypatch.setattr(
        planner, "call_model", lambda *args: pytest.fail("unexpected model call")
    )
    r = client.post("/plans", headers=op, json=dict(text=text))
    if text == "Archive inactive customers.":
        assert r.json()["status"] == "clarify"
        return
    assert r.status_code == 422
