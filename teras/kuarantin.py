"""A physical count that holds units in quarantine while the system shows the released ones only; returns that are merely announced are not there yet. English and Spanish."""
import re
from decimal import Decimal

from teras.soalan import WORDS, number
from teras.stokkumpulan import NUM, Sum, cleaned, plain

SPANISH = {word: value for value, word in enumerate("dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince".split(), 2)}
SPELLED = {word: value for word, value in WORDS.items() if value > 1}
FIGURE = re.compile(rf"(?<![\w.,-])({NUM})(?![\w%-]|[.,]\d)|\b({'|'.join([*SPANISH, *SPELLED])})\b", re.I)
SENTENCE = re.compile(r"[;?!\n]|\.(?=\s|$)")
RELEASED = re.compile(r"\b(?:released|unrestricted|available|liberad[ao]s?|disponibles?)\b", re.I)
HELD = re.compile(r"\b(?:quarantin\w*|cuarentena|on\s+hold|pending\s+inspection|await\w*\s+inspection)\b", re.I)
INSIDE = re.compile(r"\b(?:unloaded|received|arrived|inside|in\s+the\s+building|dock\w*|descarg\w+|recibid\w+|dentro|llegaron)\b", re.I)
ANNOUNCED = re.compile(r"\b(?:announced|advised|in\s+transit|not\s+(?:yet\s+)?arrived|on\s+(?:its|the)\s+way"
                       r"|anunciad\w+|en\s+tr[aá]nsito|en\s+camino|no\s+ha\s+llegado)\b", re.I)
APART = re.compile(r"\b(?:not\s+(?:part|included|counted|in)|outside|apart\s+from|on\s+top\s+of|separate\s+from|besides|excluded\s+from"
                   r"|fuera\s+de|aparte\s+de|no\s+incluid\w+)\b", re.I)
WITHIN = re.compile(r"(?<!not )(?<!no )\b(?:part\s+of|included\s+in|of\s+(?:those|these|them|which)|dentro\s+de\s+es[ao]s|incluid[ao]s\s+en)\b", re.I)
WHOLE = re.compile(r"\b(?:physical|building|on\s+site|f[ií]sico|edificio)\b", re.I)
COUNTS = re.compile(r"\b(?:includes?|including|counts?|covers?|incluye|cuenta)\b[^.;?!]{0,30}\b(?:quarantin\w*|cuarentena)\b", re.I)
PICK = re.compile(r"\b(?:pick\w*|sell\w*|sold|ship\w*|available\s+to|vender|despachar)\b[^.?!]*\?", re.I)
MOST = 6


def value_of(m):
    word = (m[2] or "").lower()
    return Decimal(SPANISH[word]) if word in SPANISH else Decimal(number(m[1] or m[2]))


def read(question, code=""):
    """The Sum of a question with released units, units held apart inside the building and a physical count that includes them, or None."""
    text = cleaned(question, code)
    if not (HELD.search(text) and WHOLE.search(text) and COUNTS.search(text)) or len(FIGURE.findall(text)) > MOST:
        return None
    released, held, coming = [], [], []
    for part in SENTENCE.split(text):
        figures = [value_of(m) for m in FIGURE.finditer(part)]
        fresh = [value for value in figures if not (value in released and (APART.search(part) or WITHIN.search(part)))]
        if not fresh:
            continue
        if len(fresh) > 1:
            return None
        if ANNOUNCED.search(part):
            coming += fresh
        elif HELD.search(part) and INSIDE.search(part) and APART.search(part) and not WITHIN.search(part):
            held += fresh
        elif RELEASED.search(part) and not HELD.search(part):
            released += fresh
        else:
            return None
    if len(released) != 1 or not held:
        return None
    total, apart = released[0] + sum(held), sum(held, Decimal(0))
    later = f" The {plain(sum(coming))} announced units are not counted." if coming else ""
    if PICK.search(text):
        return Sum(f"{plain(released[0])} units can be picked: the {plain(apart)} in quarantine are on site but blocked. The building holds {plain(total)} in all.",
                   released[0], total, {"released": released[0], "quarantined": apart, "announced": sum(coming, Decimal(0))}, [])
    return Sum(f"The building holds {plain(total)} units: {plain(released[0])} released and {plain(apart)} in quarantine.{later}",
               total, total, {"released": released[0], "quarantined": apart, "announced": sum(coming, Decimal(0))},
               ["Units in quarantine are on site but cannot be sold or picked."])
