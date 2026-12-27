"""Travel time by car, on foot or by bicycle between two places, from a routing engine over OpenStreetMap: seconds, distance, roads and the two points."""

import re

from teras import alamat, jalan
from teras.balasan import missing, reply

VERSION = "1.2.0"
METHOD = (
    "Towns are looked up in GeoNames through Open-Meteo, airports in OurAirports, landmarks in Wikipedia and street addresses on OpenStreetMap; latitude,longitude is taken "
    "as given. duration is the time in seconds of the fastest way between those two points by car, or on foot or by bicycle when the question says so, computed by Valhalla "
    "on OpenStreetMap roads with their speed limits and road classes; ferries that carry cars count. OSRM computes the way by car when Valhalla does not answer or the way is "
    "longer than it accepts, and the faster of the two is given when a ferry is on the way. No traffic, stops or closures of the day are in it. An end that lies far from any "
    "road, or a pair that no road joins, gets no figure. The distance, the main roads and the clock time of arrival are told when asked. When the question states both a "
    "distance and a speed, duration is distance / speed."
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
BY_CAR = re.compile(r"\b(?:driv(?:e|ing)|by\s+(?:car|road)|car|taxi)\b", re.I)
ASKS_ROADS = re.compile(r"\b(?:which|what|best|fastest|quickest|recommended|optimal)\b[^.?!]{0,30}\b(?:routes?|roads?|highways?|motorways?|freeways?|way)\b", re.I)
ASKS_FAR = re.compile(r"\b(?:how\s+far|distance|how\s+many\s+(?:km|kilomet(?:er|re)s|miles))\b", re.I)
CLOCK = r"(?:at|by|around|before)\s+(\d{1,2})(?::([0-5]\d))?\s*([ap]\.?m\b\.?)?(?!\s*(?:%|km|mi|hours?|minutes?|mins?|/))"
SET_OFF = re.compile(rf"\b(?:leav\w+|depart\w*|start\w*|set(?:ting)?\s+off)\b(?:(?!\b(?:arriv|reach|be|get)\w*)[^.?!]){{0,60}}?\b{CLOCK}", re.I)
BE_THERE = re.compile(rf"\b(?:arriv\w+|reach|be|get)\b[^.?!]{{0,60}}?\b{CLOCK}", re.I)
WHEN = re.compile(r"\b(?:when|what\s+time|arrival|eta)\b", re.I)
MILE = 1.609344  # km
SPEED = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*(km/h|kmh|kph|km per hour|kilomet(?:er|re)s (?:per|an) hour|mph|mi/h|miles (?:per|an) hour)\b", re.I)
LENGTH = re.compile(r"(\d[\d,]*(?:\.\d+)?)[\s-]*(km|kms|kilomet(?:er|re)s?|mi|miles?)\b", re.I)
WITHIN = re.compile(r"\b(?:in|within|under|less than)\s+(\d+(?:\.\d+)?)\s*(hours?|hrs?|h|minutes?|mins?)\b", re.I)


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


def stated(question):
    """(km, km/h) when the question gives exactly one distance and one speed, else None."""
    speeds = {float(number.replace(",", "")) * (MILE if unit[0] in "mM" else 1) for number, unit in SPEED.findall(question)}
    lengths = {float(number.replace(",", "")) * (MILE if unit[0:2].lower() == "mi" else 1) for number, unit in LENGTH.findall(SPEED.sub(" ", question))}
    return (*lengths, *speeds) if len(speeds) == len(lengths) == 1 and min(*speeds, *lengths) > 0 else None


def spell(seconds):
    hours, minutes = divmod(round(seconds / 60), 60)
    return " ".join(part for part in (f"{hours} h" if hours else "", f"{minutes} min" if minutes or not hours else "") if part)


def clock(question, seconds, start, stop):
    """"; leaving at 8:00 am you arrive ..." when the question gives one hour and asks for the other, else ""."""
    if not WHEN.search(question):
        return ""
    off, there = SET_OFF.search(question), BE_THERE.search(question)
    given = off or there
    if not given or (off and there and off[1] != there[1]):
        return ""
    hour, minute, half = int(given[1]), int(given[2] or 0), (given[3] or "").lower()[:1]
    if hour > (12 if half else 23) or (half and not hour) or not (half or given[2]):   # a bare "at 8" does not say which half of the day
        return ""
    begin = (hour % 12 + 12 * (half == "p") if half else hour) * 60 + minute
    days, end = divmod(begin + round(seconds / 60) * (1 if off else -1), 1440)

    def told(minutes):
        return f"{(minutes // 60 - 1) % 12 + 1}:{minutes % 60:02d} {'pm' if minutes >= 720 else 'am'}" if half else f"{minutes // 60:02d}:{minutes % 60:02d}"

    day = "" if not days else f" {abs(days)} day{'s' if abs(days) > 1 else ''} {'later' if days > 0 else 'earlier'}"
    here = (start if off else stop).name.partition(",")[0]
    whose = f"by the clock of {here}" if not here[:1].isdigit() and here[:1] != "-" else "by the clock of that place"
    if off:
        return f"; leaving at {told(begin)} you arrive at about {told(end)}{day}, {whose}"
    return f"; to arrive at {told(begin)} leave at about {told(end)}{day}, {whose}"


def by_figures(km, speed):
    """The arithmetic a question asks for when it brings its own distance and speed."""
    seconds = round(km / speed * 3600)
    return reply(
        f"The driving time is {seconds:,} seconds (about {spell(seconds)}): {km:,.4g} km at {speed:,.4g} km/h.",
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="computed",
        fields={"duration": seconds},
        distance_km=round(km, 1),
        limitations=["Distance and speed are taken from the question; stops and traffic are not included."],
    )


async def answer(ask, client):
    size = ask.options["read_chars"]
    if len(ask.question) <= size and (given := stated(ask.question)):
        return by_figures(*given)
    pair = ends_in(ask.question, size)
    origin, destination = ask.get("origin") or (pair[0] if pair else ""), ask.get("destination") or (pair[1] if pair else "")
    lost = [label for label, value in (("the origin", origin), ("the destination", destination)) if not value]
    if lost:
        return missing(lost, EXAMPLE, METHOD)
    written = [re.sub(r"^(?:the\s+)?(?:city\s+of\s+)?", "", name, flags=re.I) for name in (origin, destination)]
    places, readings = await alamat.both(client, *written, ask.options)
    for name, place in zip(written, places, strict=True):
        if place is None:
            return missing([f"a place that can be found on the map ({name[:60]} was not; latitude,longitude also works)"], EXAMPLE, METHOD)
    start, stop = places
    by_car = BY_CAR.search(ask.question)
    mode, word = next(((mode, word) for mode, (word, said) in MODES.items() if said.search(ask.question) and not by_car), ("auto", "driving"))
    way, more = await jalan.between(client, start, stop, mode, ask.options)
    evidence = [reading.evidence() for reading in (*readings, *more)]
    if isinstance(way, jalan.Gap):
        return no_way(way, places, word, evidence)
    return told(ask, way, places, word, by_car, evidence)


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


def told(ask, way, places, word, by_car, evidence):
    start, stop = places
    seconds, km = way.seconds, way.km
    notes = ["No live traffic is included; a rush hour can add much to it."] if word == "driving" else []
    other = None if by_car else OTHER_MODE.search(ask.question)
    if other:
        notes.insert(0, f"This is the time by car; {other.group().lower()} is not computed here.")
    asked = WITHIN.search(ask.question)
    lead = ""
    if asked and re.match(r"\W*(?:can|could|is|will|would|do|does)\b", ask.question, re.I):
        limit = float(asked[1]) * (3600 if asked[2].lower().startswith("h") else 60)
        lead = "Yes, " if seconds <= limit else "No, "
    miles = f" ({km / MILE:,.0f} miles)" if re.search(r"\bmiles?\b", ask.question, re.I) or ASKS_FAR.search(ask.question) else ""
    text = f"{'the' if lead else 'The'} {word} time from {start.name} to {stop.name} is {seconds:,} seconds (about {spell(seconds)}) over {km:,g} km{miles}"
    if way.roads and ASKS_ROADS.search(ask.question):
        text += f", by {' and '.join(filter(None, (', '.join(way.roads[:-1]), way.roads[-1])))}"
    hour = clock(ask.question, seconds, start, stop)
    if hour:
        notes.append("A border between time zones on the way is not counted in the clock time.")
    if way.ferry:
        notes.append("A ferry or shuttle train is on the way; waiting for it is not counted.")
    return reply(
        lead + text + hour + ".",
        value=seconds,
        unit="seconds",
        method=METHOD,
        confidence="partial" if other else "single",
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
