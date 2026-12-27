"""Travel time by car, on foot or by bicycle between two places, from a routing engine over OpenStreetMap: seconds, distance, roads and the two points."""

import re

from teras import alamat, cuaca, jalan, tiba
from teras.balasan import missing, reply

VERSION = "1.3.0"
METHOD = (
    "Towns are looked up in GeoNames through Open-Meteo, airports in OurAirports, landmarks in Wikipedia and street addresses on OpenStreetMap; latitude,longitude is "
    "taken as given. duration is the time in seconds of the fastest way between those two points by car, or on foot or by bicycle when the question says so, computed by "
    "Valhalla on OpenStreetMap roads with their speed limits and road classes; ferries that carry cars count. OSRM computes the way by car when Valhalla does not answer "
    "or the way is longer than it accepts, and the faster of the two is given when a ferry is on the way. No traffic, stops or closures of the day are in it. An end that "
    "lies far from any road, or a pair that no road joins, gets no figure. The distance, the main roads and the clock time of arrival are told when asked. When the "
    "question states the time of the journey, or a distance and a speed, duration is computed from those figures; stops, delays and percentages stated in it are added. A "
    "flight is estimated from the great circle, and the reply says so."
)
WHY_DISTINCT = (
    "States the two coordinates it measured between, the engine and the main roads, so the same route can be asked again, and refuses pairs no road joins."
)
EXAMPLE = "How long does it take to drive from London to Manchester?"
END = (
    r"(?=\s+(?:by|in|at|on|with|via|if|when|leaving|departing|starting|right|today|tomorrow|now|without|using|take|driving|currently|and\s+(?:how|what))\b"
    r"|,?\s+(?:eta|(?:driving|drive|travel|journey)\s+(?:time|duration)|drive|please)\b|\s*[?;!]|\.(?:\s|$)|\s*$)"
)
PLACE = r"([^?;!\n]{2,80}?)"
PAUSE = r"(?=\s+(?:at|on|around|by|now|and|for|to|heading|going|bound|right|today|tomorrow|this)\b|\s*(?-i:[;.]|,(?!\s*[A-Z])))"
PAIRS = [re.compile(rf"\bfrom\s+{PLACE}\s+to\s+{PLACE}{END}", re.I), re.compile(rf"\bbetween\s+{PLACE}\s+and\s+{PLACE}{END}", re.I)]
REVERSED = re.compile(rf"\b(?:to|reach|get\s+to|arrive\s+(?:in|at))\s+{PLACE}\s+from\s+{PLACE}{END}", re.I)
APART = re.compile(rf"\bhow\s+far\s+(?:away\s+)?is\s+(?!it\b){PLACE}\s+(?:away\s+)?from\s+{PLACE}(?:,\s+(?=in\b|by\b)|{END})", re.I)
LEAVING = re.compile(
    rf"\b(?:leav(?:e|es|ing)|depart(?:s|ing)?(?:\s+from)?|start(?:s|ing)?\s+(?:in|from|at)"
    rf"|set(?:s|ting)?\s+off\s+from|(?:I['\u2019]?m|I\s+am|we['\u2019]?re|we\s+are)\s+(?:in|at))\s+{PLACE}{PAUSE}",
    re.I,
)
BOUND_FOR = re.compile(
    r"\b(?:arriv(?:e|es|ing)\s+(?:in|at)|reach(?:es|ing)?|get(?:s|ting)?\s+to|be\s+(?:in|at)|bound\s+for|(?:heading|going|drive|driving)\s+to|for|to)"
    rf"\s+(?!be\b|get\b|reach\b|arrive\b|drive\b|go\b){PLACE}{END}",
    re.I,
)
BARE = re.compile(
    rf"(?:^\W*(?:route|trip|journey|eta|drive)\s*:\s*|^|[:,]\s*"
    rf"|\b(?:eta|drive|driving\s+time|route|distance|trip)\s+){PLACE}\s*(?:\bto\b|→|->)\s*{PLACE}{END}",
    re.I,
)
NO_PLACE = re.compile(r"(?:how|what|when|which|is|can|could|will|would|do|does|the\s+(?:drive|trip|way|route)|i|we)\b", re.I)  # the start of a sentence, not a town
TRAVEL = re.compile(r"^(?:(?:get|go|drive|travel|commute|reach|arrive|make it)\s+)?(?:(?:to|in|at)\s+)?", re.I)
MODES = {   # what the question says -> (costing model, the word in the answer)
    "pedestrian": ("walking", re.compile(r"\b(?:walk(?:ing)?|on\s+foot|hik(?:e|ing))\b", re.I)),
    "bicycle": ("cycling", re.compile(r"\b(?:cycl(?:e|ing)|bik(?:e|ing)|bicycle)\b", re.I)),
}
OTHER_MODE = re.compile(r"\b(?:train|rail|bus|subway|metro|tube|transit|public\s+transport|fly|flight|flying|plane|by\s+air|by\s+sea|ship|sail(?:ing)?)\b", re.I)
FLIES = re.compile(r"\b(?:fly|flights?|flying|plane|by\s+air)\b", re.I)
BY_CAR = re.compile(r"\b(?:driv(?:e|ing)|by\s+(?:car|road)|car|taxi)\b", re.I)
ASKS_ROADS = re.compile(r"\b(?:which|what|best|fastest|quickest|recommended|optimal)\b[^.?!]{0,30}\b(?:routes?|roads?|highways?|motorways?|freeways?|way)\b", re.I)
ASKS_FAR = re.compile(r"\b(?:how\s+far|distance|how\s+many\s+(?:km|kilomet(?:er|re)s|miles))\b", re.I)
MILE = tiba.MILE


def ends_in(question, size=600):
    """(origin, destination) as written, or None. Of a long text the first and the last `size` characters are read: the patterns are slow on more."""
    text = question.strip()
    return ends_of(text[:size]) or (ends_of(text[-size:]) if len(text) > size else None)


def ends_of(text):
    if found := APART.search(text):
        return found[1].strip(" ,"), found[2].strip(" ,")
    found = REVERSED.search(text)
    if found and not re.search(r"\bto\b", found[2], re.I):  # "to drive from A to B" is the usual order after all
        return found[2].strip(" ,"), TRAVEL.sub("", found[1]).strip(" ,")
    for pattern in PAIRS:
        if found := pattern.search(text):
            return found[1].strip(" ,"), found[2].strip(" ,")
    if (left := LEAVING.search(text)) and (right := BOUND_FOR.search(text, left.end(), left.end() + 200)):   # in two steps: one pattern for both is slow on long text
        return left[1].strip(" ,"), right[1].strip(" ,")
    if (found := BARE.search(text)) and not NO_PLACE.match(found[1]):
        return found[1].strip(" ,"), found[2].strip(" ,")
    return None


def named(place):
    """A place as the question or a parameter wrote it, when it is short enough to repeat."""
    return place if place and len(place) <= 40 and not re.match(r"[\d{\[-]", place) else ""


def by_figures(ask, own, pair):
    """The arithmetic a question asks for when it brings the figures of its own journey."""
    seconds = own.total(own.base)
    start, stop = (named(place) for place in pair)
    days = f", {seconds / 86400:,.1f} days" if re.search(r"\bdays\b", ask.question, re.I) else ""
    lead = tiba.in_time(ask.question, seconds, own.ahead) or within(ask.question, seconds)
    trip = f"{'the' if lead else 'The'} {'rest of the ' if own.ahead else ''}trip takes {tiba.in_words(seconds, ask.question)}{days}: {own.told}{own.added()}."
    hour = tiba.clock(ask.question, seconds, start, stop, own.ahead).removeprefix("; ")
    return reply(
        lead + trip + (f" {hour[0].upper()}{hour[1:]}." if hour else ""),
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="computed",
        fields={"duration": seconds},
        distance_km=round(own.km, 1) if own.km else None,
        limitations=["The figures are taken from the question; no map was asked, and stops and traffic that it does not state are not included."],
    )


def by_air(question, places, rule, evidence):
    """A flight: the great circle at a cruising speed, with time for taking off and landing."""
    start, stop = places
    km = round(cuaca.distance_km(start.lat, start.lon, stop.lat, stop.lon))
    seconds = round((km / rule["speed_kmh"] * 60 + rule["ground_min"]) * 60)
    return reply(
        f"The flight time from {start.name} to {stop.name} is {tiba.in_words(seconds, question)} over {km:,} km, by estimate.",
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="partial",
        fields={"duration": seconds},
        distance_km=km,
        minutes_by_air=round(seconds / 60),
        origin=start.name,
        destination=stop.name,
        evidence=evidence,
        limitations=[f"An estimate: the great circle at {rule['speed_kmh']} km/h plus {rule['ground_min']} minutes. No timetable, wind or connection is in it."],
    )


def within(question, seconds):
    """"Yes, " or "No, " for "can I get there in 3 hours?", else ""."""
    asked = tiba.WITHIN.search(question)
    if not asked or not re.match(r"\W*(?:can|could|is|will|would|do|does)\b", question, re.I):
        return ""
    return "Yes, " if seconds <= float(asked[1]) * (3600 if asked[2].lower().startswith("h") else 60) else "No, "


async def answer(ask, client):
    size = ask.options["read_chars"]
    own = tiba.read(ask.question) if len(ask.question) <= size else tiba.Own()
    pair = ends_in(ask.question, size)
    origin, destination = ask.get("origin") or (pair[0] if pair else ""), ask.get("destination") or (pair[1] if pair else "")
    if own.base:
        return by_figures(ask, own, (origin, destination))
    lost = [label for label, value in (("the origin", origin), ("the destination", destination)) if not value]
    if lost:
        return missing(lost, EXAMPLE, METHOD)
    written = [re.sub(r"^(?:the\s+)?(?:city\s+of\s+)?", "", name, flags=re.I) for name in (origin, destination)]
    by_car = BY_CAR.search(ask.question)
    flies = FLIES.search(ask.question) and not by_car
    places, readings = await alamat.both(client, *written, ask.options | ({"reach_km": ask.options["flight"]["reach_km"]} if flies else {}))
    for name, place in zip(written, places, strict=True):
        if place is None:
            return missing([f"a place that can be found on the map ({name[:60]} was not; latitude,longitude also works)"], EXAMPLE, METHOD)
    start, stop = places
    if flies:
        return by_air(ask.question, places, ask.options["flight"], [reading.evidence() for reading in readings])
    mode, word = next(((mode, word) for mode, (word, said) in MODES.items() if said.search(ask.question) and not by_car), ("auto", "driving"))
    way, more = await jalan.between(client, start, stop, mode, ask.options)
    evidence = [reading.evidence() for reading in (*readings, *more)]
    if isinstance(way, jalan.Gap):
        return no_way(way, places, word, evidence)
    return told(ask, own, way, places, word, by_car, evidence)


def no_way(gap, places, word, evidence):
    start, stop = places
    if gap.why == "far":
        why = f"the way is longer than the routing engine computes for {word}"
    elif gap.snapped:
        why = f"no road or car ferry joins them; the nearest road that does is {max(gap.snapped) / 1000:,.0f} km from {places[gap.snapped.index(max(gap.snapped))].name}"
    else:
        why = "no road or car ferry joins them"
    return reply(
        f"No {word} time from {start.name} to {stop.name}: {why}.",
        verdict="no_route",
        method=METHOD,
        confidence="single",
        fields={"duration": None},
        origin=start.name,
        destination=stop.name,
        evidence=evidence,
        limitations=["Only roads, paths and car ferries on OpenStreetMap are searched."],
    )


def told(ask, own, way, places, word, by_car, evidence):
    start, stop = places
    km = way.km
    seconds = own.total(km / own.speed * 3600 if own.speed else way.seconds)
    notes = ["No live traffic is included; a rush hour can add much to it."] if word == "driving" else []
    other = None if by_car else OTHER_MODE.search(ask.question)
    if other:
        notes.insert(0, f"This is the time by car; {other.group().lower()} is not computed here.")
    if own.unread:
        notes.insert(0, f"Not used, because their part in the journey is not clear: {', '.join(own.unread)}.")
    lead = tiba.in_time(ask.question, seconds) or within(ask.question, seconds)
    miles = f" ({km / MILE:,.0f} miles)" if re.search(r"\bmiles?\b", ask.question, re.I) or ASKS_FAR.search(ask.question) else ""
    text = f"{'the' if lead else 'The'} {word} time from {start.name} to {stop.name} is {tiba.in_words(seconds, ask.question)} over {km:,g} km{miles}"
    if own.changes:
        text += f"{f' at {own.speed:,.4g} km/h' if own.speed else ''}{own.added()}"
    if way.roads and ASKS_ROADS.search(ask.question):
        text += f", by {' and '.join(filter(None, (', '.join(way.roads[:-1]), way.roads[-1])))}"
    hour = tiba.clock(ask.question, seconds, start.name, stop.name)
    if hour:
        notes.append("A border between time zones on the way is not counted in the clock time.")
    if way.ferry:
        notes.append("A ferry or shuttle train is on the way; waiting for it is not counted.")
    return reply(
        lead + text + hour + ".",
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="partial" if other or own.unread else "single",
        fields={"duration": seconds},
        distance_km=km,
        origin=start.name,
        destination=stop.name,
        origin_coordinates=[start.lat, start.lon],
        destination_coordinates=[stop.lat, stop.lon],
        main_roads=list(way.roads),
        engine=way.engine,
        evidence=evidence,
        limitations=[
            *notes,
            "A town is one point here, so another address in it changes the figure by minutes.",
            f"Routes from {way.engine} on data © OpenStreetMap contributors, ODbL.",
        ],
    )
