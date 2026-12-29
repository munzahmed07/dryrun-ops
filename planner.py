"""Interpret untrusted text, then independently constrain the proposed operation."""

import os
import re
from typing import Literal

from core import call_model, span
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal["archive", "reactivate", "flag", "categorize"]
    months: int = Field(ge=1, le=60, strict=True)
    category: Literal["standard", "priority", "vip", "none"] = "none"


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    summary: str = Field(min_length=5, max_length=360)


WORDS = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split()
NUM = {word: i for i, word in enumerate(WORDS)}
NUM.update(a=1, an=1)
PERIOD = r"(?:(\d+|" + "|".join(NUM) + r")\s+)?(months?|years?)"
VERBS = {
    "archive": r"archive|archival|deactivate",
    "reactivate": r"reactivate|restore|unarchive",
    "flag": r"flag|mark for review",
    "categorize": r"categorize|categorise|classify|assign|set|move|tag|upgrade",
}
MISSING = "How long must customers have been inactive? Reply with a duration such as 12 months."


def norm(text):
    return " ".join(text.lower().replace("’", "'").split()).strip(" .?!")


def duration(text):
    matches = list(re.finditer(r"\b" + PERIOD + r"\b", text))
    if not matches:
        return None
    if len(matches) != 1:
        raise HTTPException(422, "Choose one inactivity period.")
    match = matches[0]
    token, unit = match.groups()
    if token is None:
        if unit != "year" or not re.search(r"\b(past|last) $", text[: match.start()]):
            return None
        token = "one"
    if re.search(
        r"[\d.+-]\s*$|\b(?:twenty|thirty|forty|fifty|hundred) $", text[: match.start()]
    ):
        raise HTTPException(422, "Use one whole number of months.")
    count = int(token) if token.isdigit() else NUM[token]
    months = count * (12 if unit.startswith("year") else 1)
    if not 1 <= months <= 60:
        raise HTTPException(422, "Use 1–60 months.")
    return months


def inspect_request(text):
    t = norm(text)
    if re.search(
        r"\b(delete|erase|remove|purge|drop|except|exclude|unless|only|or|ignore|never|cancel|undo|skip|without approval|do not|don't|cannot|not archive|not flag|not reactivate|not categorize|unflag|less than|within|recently|under|at most|since|where|region|city|named|located|whose|balance|spent|country|from|before|after)\b|[;<>]|\d+[./-]\d",
        t,
    ):
        raise HTTPException(
            422,
            "Use one positive operation and an inactivity period. Extra filters and destructive requests are unsupported.",
        )
    allowed = set(
        "can could would will you please i want to for me all archive archival deactivate reactivate restore unarchive flag mark review categorize categorise classify assign set move tag upgrade customer customers accounts account client clients the are that who whose inactivity inactive dormant idle no orders purchases without a an any order purchase have has did not made purchased bought ordered shopped last past year years month months in and prepare them find identify as category priority standard vip segment change their been during over more than at least with anything had it is add of list be put show these every those currently".split()
    ) | set(NUM)
    if (
        set(
            re.findall(
                r"[a-z]+",
                t.replace("haven't", "have not")
                .replace("hasn't", "has not")
                .replace("didn't", "did not"),
            )
        )
        - allowed
    ):
        raise HTTPException(
            422,
            "Unsupported wording or filter. Use a single action, customers and an inactivity duration.",
        )
    if re.search(
        r"\bnot\b(?! (?:made|purchased|bought|ordered|shopped))|\bmore than\b", t
    ):
        raise HTTPException(
            422, "Use an affirmative request with an inclusive inactivity period."
        )
    ops = [k for k, v in VERBS.items() if re.search(r"\b(?:" + v + r")\b", t)]

    if len(ops) != 1 or not re.search(r"\b(customers?|accounts?|clients?)\b", t):
        raise HTTPException(
            422, "Choose one customer action: archive, reactivate, flag or categorize."
        )
    if not re.search(
        r"\b(inactive|dormant|inactivity|idle|no (?:orders|purchases)|without (?:a |any )?(?:purchases?|orders?)|(?:haven't|have not|hasn't|has not|didn't|did not) (?:made|purchased|bought|ordered|shopped)|last (?:order|purchase))\b",
        t,
    ):
        raise HTTPException(422, "Specify inactivity based on the last purchase.")
    if re.search(
        r"\bno (?:archive|archival|reactivate|flag|categorize)|\b(?:vip|standard|priority) (?:customers|clients|accounts)\b",
        t,
    ):
        raise HTTPException(
            422, "Use a positive request without additional scope filters."
        )
    if re.search(
        r"\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|[0-9]+) (?:inactive |dormant )?(?:customers|clients|accounts)\b",
        t,
    ):
        raise HTTPException(422, "Account count limits are unsupported.")
    categories = re.findall(r"\b(standard|priority|vip)\b", t)
    if len(categories) != int(ops[0] == "categorize"):
        raise HTTPException(
            422,
            "Use one target category (standard, priority or VIP) only for categorization.",
        )
    m = duration(t)
    if m is None:
        if re.search(r"\d|\b(days?|weeks?|months?|years?)\b", t):
            raise HTTPException(422, "Specify a whole period in months or years.")
        raise HTTPException(422, MISSING)
    if len(re.findall(r"\d+", t)) > 1:
        raise HTTPException(422, "Choose one period.")
    return Plan(
        operation=ops[0], months=m, category=categories[0] if categories else "none"
    )


def parse(text, trace=None, offline=False):
    events = trace if trace is not None else []
    # Screen unsupported or incomplete input before sending it to a provider.
    if not os.getenv("MODEL") or offline or not duration(norm(text)):
        return inspect_request(text)
    if re.search(
        r"\b(delete|erase|drop|purge|remove|ignore|never|or|not archive|do not)\b",
        norm(text),
    ):
        raise HTTPException(422, "Unsupported or conflicting instructions.")
    with span(events, "Model proposal"):
        proposed = call_model(
            "Propose one customer operation. Map archival to archive, restore to reactivate, review to flag, assigning a segment to categorize. Convert inactivity to whole months. Past year means 12 months. Category must be none unless categorizing. Never execute.",
            text,
            Plan,
        )
    evidence = inspect_request(text)
    if proposed != evidence:
        raise HTTPException(
            422,
            "The proposal disagrees with the request. Restate the operation, duration and target clearly.",
        )
    return proposed
