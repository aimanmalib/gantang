"""The days of a forecast one by one, for a question that asks for each of them."""
import datetime as dt
import re

EACH = re.compile(r"\bday[- ]by[- ]day\b|\b(?:each|every|per)\s+day\b|\bdaily\s+(?:highs?|lows?|forecasts?|outlook|breakdown|temperatures?|weather|max\w*|min\w*)\b"
                  r"|\bfor\s+each\s+of\s+the\b", re.I)
MOST = 10   # days written out; the rest stays in the fields


def rows(agencies, start, end, sky):
    """[{date, high, low, rain chance, condition}] of every local day that the window touches and an agency covers; `sky` names the weather of a stretch."""
    out, first = [], start
    while first < end:
        after = min(end, dt.datetime.combine(first.date() + dt.timedelta(days=1), dt.time(), first.tzinfo))
        held = [found for series in agencies if (found := series.inside(first, after))]
        if held and after - first >= dt.timedelta(hours=12):   # the last night of the window is no day
            chances = [row[2] for row in held if row[2] is not None]
            chance = round(sum(chances) / len(chances)) if chances else None
            high, low = (round(sum(row[at] for row in held) / len(held), 1) for at in (0, 1))
            out.append({"date": first.date().isoformat(), "temp_max_c": high, "temp_min_c": low,
                        "precipitation_probability_pct": chance, "condition": sky(first, after, chance)})
        first = after
    return out


def told(days, show):
    """"Friday 1 January: 31.3 / 17.1 °C, clear sky, rain 0 %; ..." """
    parts = []
    for row in days[:MOST]:
        day = dt.date.fromisoformat(row["date"])
        wet = f", {row['precipitation_mm']:g} mm" if row.get("precipitation_mm") is not None else ""
        rain = f", chance of rain {row['precipitation_probability_pct']} %" if row.get("precipitation_probability_pct") is not None else ""
        sky = f", {row['condition']}" if row.get("condition") else ""
        parts.append(f"{day:%A} {day.day} {day:%B}: high {show(row['temp_max_c'])}, low {show(row['temp_min_c'])}{sky}{wet}{rain}")
    return "; ".join(parts) + "."
