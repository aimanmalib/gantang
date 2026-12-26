"""A limit in a question ("above $10 billion?", "more than 100 ETH?"): the reply opens with the yes or no that the figure decides."""

import re

LIMIT = re.compile(
    r"\b(above|over|exceed\w*|(?:more|greater|higher|larger|bigger) than"
    r"|below|under|at least|at most|(?:less|lower|smaller) than)\s+(?:usd\s*|us)?\$?\s?(\d[\d,]*(?:\.\d+)?)\s*"
    r"(k|m|b|t|thousand|million|billion|trillion|bn|mn)?\b(?!\s*(?:days?|hours?|minutes?|weeks?|months?|years?|blocks?|%))",
    re.I,
)
SCALE = {"k": 1e3, "t": 1e12, "m": 1e6, "b": 1e9, "thousand": 1e3, "trillion": 1e12}


def decided(question, body):
    """The reply with a yes or no in front when the question sets a limit ("above $10 billion?")."""
    limit = LIMIT.search(question)
    if not limit or body.get("value") is None or not re.search(r"(?:^|[.,;:]\s*)(?:is|are|does|do|has|have|was|were|did|had)\b", question, re.I):
        return body
    unit = (limit[3] or "").lower()
    bar = float(limit[2].replace(",", "")) * (SCALE.get(unit) or SCALE.get(unit[:1], 1))
    more = re.match(r"above|over|exceed|more|greater|higher|larger|bigger", limit[1], re.I)
    met = (
        body["value"] >= bar
        if limit[1].lower() == "at least"
        else body["value"] <= bar
        if limit[1].lower() == "at most"
        else body["value"] > bar
        if more
        else body["value"] < bar
    )
    lead = "Yes, " if met else "No, "
    return {key: lead + re.sub(r"^The ", "the ", value) if value == body["answer"] and isinstance(value, str) else value for key, value in body.items()}
