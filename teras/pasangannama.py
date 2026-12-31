"""One name set beside one entry of a list, both given in the question with their countries: is it the same party? Nothing but the two names is compared."""
import re
from dataclasses import replace
from typing import NamedTuple

QUOTE = r"['\"“‘](?P<{0}>[^'\"“”‘’]{{3,80}})['\"”’]"
PLACE = r"(?:\s*,?\s*(?:\(\s*)?(?:which\s+is\s+)?(?:registered|based|incorporated|located|domiciled)?\s*(?:in|of)\s+(?:the\s+)?(?P<{0}>[A-Z][A-Za-z]+(?:\s[A-Z][a-z]+)?)\)?)?"
PAIR = re.compile(rf"{QUOTE.format('one')}{PLACE.format('home')}\s*,?\s*(?:against|versus|vs\.?|with|to|(?:the\s+)?same\s+(?:\w+\s+)?as)"
                  rf"\s+(?P<list>[^'\"“‘.?]{{0,60}}?\b(?:entry|entries|name"
                  rf"|listing|target|designation)\b)"
                  rf"[^'\"“‘.?]{{0,20}}{QUOTE.format('two')}{PLACE.format('away')}")
FORMS = frozenset("ltd limited llc inc incorporated co company corp corporation plc gmbh ag sa srl bv nv pte pvt private est establishment the and "
                  "of".split())
TRADE = frozenset("trading trade import export imports exports general group holding holdings international global industries "
                  "industrial services shipping commercial enterprises".split())


class Told(NamedTuple):
    match: bool | None
    text: str
    name: str

    async def through(self, answer, ask, client):
        """What the two names say, then the usual search of the lists for the first of them."""
        body = await answer(replace(ask, question=f'Is "{self.name}" on a sanctions list?', params={"name": self.name}), client)
        text = f"{self.text} The lists themselves: {body['answer']}"
        if self.match is False and body.get("matched"):   # another entry fits the name: that comes first
            text = f"{body['answer']} Beside the entry named in the question: {self.text}"
        return body | {"answer": text, "pair_match": self.match}


def words(name):
    return [word for word in re.findall(r"[^\W_]+", name.lower()) if word not in FORMS]


def read(question):
    """The Told of the pair, or None when the question gives no such pair."""
    m = PAIR.search(question)
    if not m:
        return None
    one, two, home, away = m["one"].strip(), m["two"].strip(), m["home"], m["away"]
    ours, theirs = words(one), words(two)
    if not ours or not theirs:
        return None
    apart = bool(home and away and home.lower() != away.lower())
    where = f"; one is in {home} and the other in {away}" if apart else ""
    shared = [word for word in ours if word in theirs]
    if set(ours) == set(theirs):
        verdict = None if apart else True
        lead = f"Possible match: {one} and the entry {two} are the same name" if apart else f"Yes, {one} has the same name as the entry {two}"
        return Told(verdict, f"{lead}{where}. Compare the registration number and the address before you decide.", one)
    if not [word for word in shared if word not in TRADE]:
        return Told(False, f"No match: {one} and the entry {two} share no distinctive part of their names{where}.", one)
    return Told(False, f"No confirmed match: {one} and the entry {two} share only \"{' '.join(shared)}\", and the rest of the names differs{where}. "
                "A shared part is not the same entity; compare the registration number, address and owners before you clear it.", one)
