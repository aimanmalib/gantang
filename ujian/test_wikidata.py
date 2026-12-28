"""Wikidata's second road: when the API refuses, the query service gives the same facts in the same shape."""
import asyncio
import datetime as dt
import json

import pytest

from app import run
from teras import katalog
from teras.klien import Reading, SourceDown
from teras.wikidata import asked_of

E = "http://www.wikidata.org/entity/"


def rows(*held):
    return {"results": {"bindings": [{key: {"value": value} for key, value in row.items()} for row in held]}}


def statement(item, name, value, rank="Normal", **more):
    return {"item": E + item, "prop": f"http://www.wikidata.org/prop/{name}", "value": value, "rank": f"http://wikiba.se/ontology#{rank}Rank"} | more


class Service:
    """The API refuses; the query service answers in the order the questions come."""
    def __init__(self, *replies):
        self.replies, self.asked = list(replies), []

    def now(self):
        return dt.datetime(2026, 12, 28, tzinfo=dt.UTC)

    async def fetch(self, source, params=None, **_):
        self.asked.append((source, params))
        if source == "wikidata" or not self.replies:
            raise SourceDown("Wikidata (Wikimedia Foundation) did not answer")
        return Reading(source, "Wikidata (Wikimedia Foundation)", "https://query.wikidata.org/sparql", json.dumps(self.replies.pop(0)).encode(), "2026-12-28T00:00:00Z")


SEARCH = rows({"item": E + "Q2", "at": "1", "label": "Vantor Records"}, {"item": E + "Q1", "at": "0", "label": "Vantor Group", "other": "Vantor AG"},
              {"item": E + "Q1", "at": "0", "label": "Vantor Group", "other": "Vantor"})
FACTS = rows({"item": E + "Q1", "label": "Vantor Group"}, {"item": E + "Q2", "label": "Vantor Records"},
             statement("Q1", "P1128", "9100", time="2021-12-31T00:00:00Z", precision="11"), statement("Q1", "P1128", "9400", time="2023-01-01T00:00:00Z", precision="9"),
             statement("Q1", "P1128", "99", "Deprecated", time="2025-01-01T00:00:00Z", precision="9"),
             statement("Q1", "P856", "https://www.vantor.example/"), statement("Q1", "P452", E + "Q7"), statement("Q1", "P159", E + "Q8"),
             statement("Q2", "P159", "_:unknown"))
WORDS = rows({"item": E + "Q7", "label": "sensors"}, {"item": E + "Q8", "label": "Millbrook"})


def ask(question, client):
    return asyncio.run(run(katalog.live()["company-enrich"], {"question": question}, client))


def test_the_query_service_answers_when_the_api_refuses():
    client = Service(SEARCH, FACTS, WORDS)
    body = ask("How many employees does Vantor have?", client)
    assert body["answer"].startswith("Vantor Group (vantor.example): 9,400 employees in 2023; industry sensors; headquarters Millbrook, by Wikidata (Q1).")
    assert (body["employee_count"], body["confidence"], "Vantor is another name of Vantor Group" in body["answer"]) == (9400, 0.85, True)
    assert [source for source, _ in client.asked] == ["wikidata", "wikidata-query"] * 3


def test_a_name_with_quotes_stays_a_name_in_the_query():
    client = Service(rows())
    asyncio.run(asked_of(client, action="wbsearchentities", search='Van" . } SERVICE "tor', limit=5))
    assert 'mwapi:search "Van\\" . } SERVICE \\"tor"; mwapi:language' in client.asked[1][1]["query"]


def test_an_unknown_value_is_no_statement():
    held = asyncio.run(asked_of(Service(FACTS), action="wbgetentities", ids="Q1|Q2", props="labels|claims")).json()["entities"]
    assert held["Q2"] == {"id": "Q2", "labels": {"en": {"value": "Vantor Records"}}, "claims": {}} and len(held["Q1"]["claims"]["P1128"]) == 3


@pytest.mark.parametrize("broken", [{"results": {}}, {"results": {"bindings": [3]}}, ["x"], {"error": "x"}])
def test_another_shape_is_a_source_that_did_not_answer(broken):
    assert ask("How many employees does Vantor have?", Service(broken))["verdict"] == "source_unavailable"
    assert ask("How many employees does Vantor have?", Service())["verdict"] == "source_unavailable"
