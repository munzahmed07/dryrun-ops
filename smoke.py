"""Exercise a disposable Compose stack. Never run against a shared database."""
import sys
import time

import httpx
from dotenv import dotenv_values

keys = dotenv_values(".env")
live = "--live" in sys.argv
model = "qwen3:1.7b" if live else "rules"
api = httpx.Client(base_url="http://127.0.0.1:8202", timeout=650, trust_env=False)
for n in range(60):
    try:
        if api.get("/health", timeout=3).raise_for_status().json()["ok"]:
            break
    except httpx.HTTPError:
        pass
    time.sleep(2)
else:
    raise RuntimeError("API or database did not become ready")


def call(path, body=None, role="OPERATOR"):
    headers = {"Authorization": "Bearer " + keys[role + "_TOKEN"]}
    response = api.request("GET" if body is None else "POST", path, json=body, headers=headers)
    if response.is_error:
        print(response.json().get("detail"))
    return response.raise_for_status().json()


before = call("/customers")
plan = call("/plans", {"text": "Archive customers inactive for 12 months"})
assert plan["model"] == model and plan["status"] == "pending"
assert plan["plan"]["months"] == 12 and plan["plan"]["operation"] == "archive"
assert before == call("/customers")
if live:
    assert any(t["step"] == "Model proposal" for t in plan["trace"])
    assert plan["explanation"] and not plan["explanation"].startswith("Summary unavailable")
    print("Qwen3 proposed the expected action and generated an impact summary.")
else:
    path = "/runs/" + plan["id"]
    assert call(path + "/approve", {}, "REVIEWER")["verified"]
    assert call(path + "/rollback", {}, "REVIEWER")["verified"]
    after = call("/customers")
    changed = {r["id"] for r in plan["rows"]}
    assert after == [{**r, "version": r["version"] + 2} if r["id"] in changed else r for r in before]
    print("Approval and rollback verified in the disposable database.")
