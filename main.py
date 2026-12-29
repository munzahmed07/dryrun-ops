import calendar
import os
import re
import time
from datetime import date
from typing import Literal, TypedDict
from uuid import uuid4

from core import Base, Run, app, auth, call_model, db, require, span
from fastapi import Depends, HTTPException
from langgraph.graph import END, START, StateGraph
from mcp.server.fastmcp import FastMCP
from mcp.shared.memory import create_connected_server_and_client_session
from planner import MISSING, PERIOD, Explanation, norm, parse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Boolean, Column, Date, Integer, String, select, update
from sqlalchemy.orm import Session


class Customer(Base):
    __tablename__ = "directory_v2"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)
    purchased = Column(Date, nullable=False, index=True)
    archived = Column(Boolean, default=False, nullable=False)
    flagged = Column(Boolean, default=False, nullable=False)
    category = Column(String, default="standard", nullable=False)
    version = Column(Integer, default=1, nullable=False)


class Draft(Base):
    __tablename__ = "clarifications_v2"
    id = Column(String, primary_key=True, default=lambda: uuid4().hex)
    text = Column(String, nullable=False)
    expiry = Column(Integer, nullable=False)
    used = Column(Boolean, default=False, nullable=False)


def cutoff(months, today):
    y, m = divmod(today.year * 12 + today.month - 1 - months, 12)
    return date(y, m + 1, min(today.day, calendar.monthrange(y, m + 1)[1]))


Base.metadata.create_all(db)


def seed():
    prefixes = "Alder Birch Juniper Nova Cedar Drift Elm Fern Grove Harbor Indigo Jade Kite Lotus Mango North Oak Pearl Quartz River".split()
    suffixes = "Studio Works Trading Textile Press Labs Supply House Design Media Books Kitchen Optics Foundry Audio".split()
    with Session(db) as s:
        if s.scalar(select(Customer.id).limit(1)):
            return
        for i in range(300):
            s.add(
                Customer(
                    id=i + 1,
                    name=prefixes[i // 15] + " " + suffixes[i % 15],
                    purchased=cutoff((i * 17) % 48, date.today()),
                    archived=i % 7 == 0,
                    flagged=i % 11 == 0,
                    category=["standard", "standard", "priority", "vip", "standard"][
                        i % 5
                    ],
                )
            )
        s.commit()


if os.getenv("DEMO_SEED", "1") == "1":
    seed()


def snapshot(c):
    return dict(
        id=c.id,
        name=c.name,
        purchased=str(c.purchased),
        version=c.version,
        archived=c.archived,
        flagged=c.flagged,
        category=c.category,
    )


@app.get("/customers")
def directory(role=Depends(auth)):
    with Session(db) as s:
        return [snapshot(c) for c in s.scalars(select(Customer).order_by(Customer.id))]


server = FastMCP("Read-only directory")


@server.tool()
def candidates(
    before: str,
    operation: Literal["archive", "reactivate", "flag", "categorize"],
    category: str,
) -> list[dict]:
    """Read an ordered snapshot. Only archived accounts can be restored."""
    query = select(Customer).where(
        Customer.purchased <= date.fromisoformat(before),
        Customer.archived.is_(operation == "reactivate"),
    )
    if operation == "flag":
        query = query.where(Customer.flagged.is_(False))
    if operation == "categorize":
        query = query.where(Customer.category != category)
    with Session(db) as s:
        return [snapshot(c) for c in s.scalars(query.order_by(Customer.id).limit(251))]


class Request(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=350)
    draft: str | None = None
    offline: bool = False


class Workflow(TypedDict, total=False):
    text: str
    plan: dict
    before: str
    rows: list
    trace: list
    offline: bool
    risk: str
    impact: str
    explanation: str
    field: str
    value: bool | str
    summary: str


def interpret(state):
    with span(state["trace"], "Validate request", "OPERATOR"):
        plan = parse(state["text"], state["trace"], state["offline"])
        return dict(
            plan=plan.model_dump(), before=str(cutoff(plan.months, date.today()))
        )


async def preview(state):
    p = state["plan"]
    with span(state["trace"], "MCP candidate lookup"):
        async with create_connected_server_and_client_session(server) as client:
            result = await client.call_tool(
                "candidates",
                dict(
                    before=state["before"],
                    operation=p["operation"],
                    category=p["category"],
                ),
            )
        if result.isError:
            raise HTTPException(503, "Directory unavailable")
        rows = result.structuredContent["result"]
        if len(rows) > 250:
            raise HTTPException(
                409, "Over 250 matches. Increase the inactivity period."
            )
        return {"rows": rows}


def assess(state):
    p = state["plan"]
    op = p["operation"]
    n = len(state["rows"])
    field, value, effect = {
        "archive": (
            "archived",
            True,
            "Hide matching active accounts from active searches. Retain their data.",
        ),
        "reactivate": (
            "archived",
            False,
            "Return archived accounts to active searches.",
        ),
        "flag": (
            "flagged",
            True,
            "Mark active accounts for review. Access stays unchanged.",
        ),
        "categorize": (
            "category",
            p["category"],
            "Replace the current category with "
            + p["category"]
            + " on active accounts.",
        ),
    }[op]
    risk = (
        "low"
        if n == 0
        else "high"
        if n >= 100
        else "medium"
        if n >= 25 or field == "archived"
        else "low"
    )
    summary = f"{op.title()} · {n} matches · {p['months']} months"
    explanation = ""
    if os.getenv("MODEL") and not state["offline"] and n:
        with span(state["trace"], "Impact summary"):
            try:
                explanation = call_model(
                    "Summarize the proposed customer change in one short sentence. Approval is required. Do not claim execution or invent facts.",
                    summary + ". " + effect,
                    Explanation,
                ).summary
            except HTTPException:
                explanation = "Summary unavailable. Review the verified change below."
    return dict(
        field=field,
        value=value,
        risk=risk,
        impact=effect,
        explanation=explanation,
        summary=summary,
    )


builder = StateGraph(Workflow)
builder.add_sequence([interpret, preview, assess])
builder.add_edge(START, "interpret")
builder.add_edge("assess", END)
workflow = builder.compile()


@app.post("/plans")
async def propose(req: Request, role=Depends(require("OPERATOR"))):
    text = req.text
    if req.draft:
        if not re.fullmatch(PERIOD, norm(text)):
            raise HTTPException(
                422, "Reply with just a period such as 18 months, or cancel."
            )
        with Session(db) as s:
            draft = s.get(Draft, req.draft)
            if not draft or draft.used or draft.expiry <= time.time():
                conflict()
            text = norm(draft.text) + " for " + norm(text)
    try:
        state = await workflow.ainvoke(dict(text=text, trace=[], offline=req.offline))
    except HTTPException as e:
        if e.detail != MISSING or req.draft:
            raise
        with Session(db, expire_on_commit=False) as s:
            d = Draft(text=text, expiry=int(time.time()) + 900)
            s.add(d)
            s.commit()
            return dict(status="clarify", draft=d.id, question=MISSING)
    state.update(
        expires=time.time() + 86400,
        model="rules" if req.offline else os.getenv("MODEL") or "rules",
    )
    with Session(db, expire_on_commit=False) as s, s.begin():
        if req.draft:
            if (
                s.execute(
                    update(Draft)
                    .where(
                        Draft.id == req.draft,
                        Draft.used.is_(False),
                        Draft.expiry > int(time.time()),
                    )
                    .values(used=True)
                ).rowcount
                != 1
            ):
                conflict()
        run = Run(status="pending" if state["rows"] else "empty", data=state)
        s.add(run)
        s.flush()
        return run.export()


def conflict():
    raise HTTPException(
        409, "Snapshot changed, already used or expired. Refresh and preview again."
    )


def change(s, data, undo):
    field = data["field"]
    if field not in ("archived", "flagged", "category"):
        conflict()
    targets = {}
    for row in data["rows"]:
        expected = dict(row)
        expected["purchased"] = date.fromisoformat(row["purchased"])
        if undo:
            expected[field] = data["value"]
            expected["version"] += 1
        target = row[field] if undo else data["value"]
        values = {field: target, "version": expected["version"] + 1}
        stmt = (
            update(Customer)
            .where(*(getattr(Customer, k) == v for k, v in expected.items()))
            .values(**values)
        )
        if s.execute(stmt).rowcount != 1:
            conflict()
        targets[row["id"]] = {**row, **values}
    actual = {
        c.id: snapshot(c)
        for c in s.scalars(select(Customer).where(Customer.id.in_(list(targets))))
    }
    if actual != targets:
        conflict()


@app.post("/runs/{rid}/{decision}")
def decide(
    rid: str,
    decision: Literal["approve", "reject", "rollback"],
    role=Depends(require("REVIEWER")),
):
    undo = decision == "rollback"
    expected = "applied" if undo else "pending"
    target = {"approve": "applied", "reject": "rejected", "rollback": "reversed"}[
        decision
    ]
    with Session(db, expire_on_commit=False) as s, s.begin():
        # The conditional write serializes concurrent decisions on the same run.
        claim = s.execute(
            update(Run)
            .where(Run.id == rid, Run.status == expected)
            .values(status=target)
        )
        if claim.rowcount != 1:
            conflict()
        run = s.get(Run, rid)
        data = run.data
        trace = list(data["trace"])
        with span(trace, decision, role):
            if decision != "reject":
                if not undo and time.time() > data["expires"]:
                    conflict()
                change(s, data, undo)
        run.data = {**data, "trace": trace, "verified": decision != "reject"}
        return run.export()
