"""A vendor packet that stands in the question: tax number, bank account, registration, certificate and sanctions result, each held against the packet's own figures and the
rules of its numbers. Nothing is looked up: a number that is written correctly can still belong to nobody."""
import re
from functools import cache

import yaml

from teras import tarikh
from teras.tetapan import ROOT


@cache
def rules():
    return yaml.safe_load((ROOT / "config" / "pakej-vendor.yaml").read_text(encoding="utf-8"))


@cache
def label():
    names = sorted(((name, field) for field, held in rules()["labels"].items() for name in held), key=lambda pair: -len(pair[0]))
    form = "|".join(re.escape(name) for name, _ in names)
    return re.compile(rf"(?:^|[\n;•*]|\s[-–|]|(?<=[.:]))\s*(?P<name>{form})\s*(?P<more>\([^)\n]{{0,40}}\))?\s*:\s*", re.I), dict(names)


def packet(text):
    """{field: value} of the labelled rows; a field that is written twice with two values makes the packet unreadable (None)."""
    form, fields = label()
    marks, held = list(form.finditer(text)), {}
    for at, m in enumerate(marks):
        end = marks[at + 1].start() if at + 1 < len(marks) else len(text)
        value = re.split(r"\n|\s[-–|•]\s", text[m.end():end])[0].strip(" .;,-")
        field = fields[m["name"].lower()]
        if field == "sanctions":
            value = re.split(r"[.;?]\s", value)[0]
        if field == "sanctions" and m["more"]:
            value = f"{m['more']} {value}"
        if value and held.setdefault(field, value) != value:
            return None
    return held


def plain(name):
    """A name for comparing: only case, punctuation and the forms that mean the same (Ltd, Limited) are set aside."""
    words = re.sub(r"[^\w\s]", " ", name.lower().replace("&", " and ").replace(".", "")).split()
    return [rules()["same_words"].get(word, word) for word in words]


def german(number):
    """The check digit of a German VAT number (ISO 7064, modulus 11, 10)."""
    left = 10
    for figure in number[:8]:
        total = (int(figure) + left) % 10 or 10
        left = 2 * total % 11
    return (11 - left) % 10 == int(number[8])


FIGURES = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def indian(number):
    """(fine, what was found) for an Indian GST number: its form, its state and its check character (a sum in base 36 with the weights 1 and 2)."""
    rule = rules()["gstin"]
    if not (m := re.fullmatch(rule["form"], number)):
        return False, f"{number} does not have the form of a GSTIN"
    if not rule["states"][0] <= int(m[1]) <= rule["states"][1] and int(m[1]) not in rule["other_states"]:
        return False, f"{number} starts with {m[1]}, which is no state code"
    worth = [FIGURES.index(char) * (1 + at % 2) for at, char in enumerate(number[:14])]
    right = FIGURES[-sum(value // 36 + value % 36 for value in worth) % 36]
    return (True, f"{number} is written correctly") if number[14] == right else (False, f"{number} fails its check character ({number[14]}, but {right} is right)")


def tax(held):
    """(fine, what was found) for the VAT number; None without one of a member state."""
    number = re.sub(r"[\s.-]", "", held.get("tax", "")).upper()
    if len(number) == 15 and number[:2].isdigit() and held.get("country", "India").title() == "India":
        return indian(number)
    prefix, rest = ("EL" if number[:2] == "GR" else number[:2]), number[2:]
    if prefix not in rules()["vat_forms"] or not rest:
        return None
    form, words = rules()["vat_forms"][prefix]
    home = rules()["countries"].get(held.get("country", "").title())
    if not re.fullmatch(form, rest):
        have = f"{len(rest)} digits" if rest.isdigit() else f"“{rest}”"
        return False, f"{number} has {have} after {number[:2]}, and a valid number has {words}"
    if home and home != prefix:
        return False, f"{number} is a number of another country than {held['country']}"
    if prefix == "DE" and not german(rest):
        return False, f"{number} fails its check digit"
    return True, f"{number} is written correctly"


def bank(held):
    """Name of the holder against the legal name, and the IBAN by its length and its check digits (ISO 13616)."""
    if "holder" not in held:
        return None
    if plain(held["holder"]) != plain(held["name"]):
        return False, f"the account holder is {held['holder']}, not {held['name']}"
    if "ifsc" in held and not re.fullmatch(rules()["ifsc"], held["ifsc"].upper()):
        return False, f"{held['ifsc']} does not have the form of an IFSC"
    code = re.sub(r"\s", "", held.get("iban", "")).upper()
    if code:
        right = re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{10,30}", code) and len(code) == rules()["iban_length"].get(code[:2], len(code))
        if not right or int("".join(str(int(char, 36)) for char in code[4:] + code[:4])) % 97 != 1:
            return False, f"the IBAN {code[:4]}…{code[-4:]} fails its check digits"
    return True, "the account is in the vendor's own name"


def registration(held):
    if "cin" in held and not re.fullmatch(rules()["cin"], held["cin"].upper()):
        return False, f"{held['cin']} does not have the form of a CIN"
    if not {"extract", "registry", "cin"} & set(held):
        return None
    if "extract" in held and plain(held["extract"]) != plain(held["name"]):
        return False, f"the register names {held['extract']}, not {held['name']}"
    if re.search(rules()["dead"], held.get("registry_state", ""), re.I):
        return False, f"the register gives the company as {held['registry_state']}"
    return True, "the register extract has the same name" if "extract" in held else "a register number is given"


def certificate(held, day):
    if "expires" not in held:
        return None
    ends = [found for _, found in tarikh.dates(held["expires"], day)]
    if len(ends) != 1:
        return None
    return (True, f"the certificate runs until {ends[0]}") if ends[0] >= day else (False, f"the certificate expired on {ends[0]}, before {day}")


def sanctions(held):
    said = held.get("sanctions", "")
    if re.search(rules()["clean"], said, re.I):
        return True, "no sanctions hit"
    return (False, f"the sanctions screening gives “{said.split(')')[-1].strip()}”") if re.search(rules()["hit"], said, re.I) else None


def read(question, today):
    """(sentence, whether everything passes, {check: (fine, words)}, the packet) or None without a name and three checks that can be decided."""
    held = packet(question)
    if not held or "name" not in held or re.search(r"\b(?:is|are|were)\s+(?:waived|not\s+required|exempt)\b", question, re.I):
        return None
    days = [found for _, found in tarikh.dates(held.get("day", ""), today)]
    day = days[0] if len(days) == 1 else today
    checks = {"tax identifier": tax(held), "bank account ownership": bank(held), "registration": registration(held), "certificate": certificate(held, day),
              "sanctions clearance": sanctions(held)}
    checks = {name: found for name, found in checks.items() if found}
    if len(checks) < 3:
        return None
    bad = {name: words for name, (fine, words) in checks.items() if not fine}
    good = [name for name in checks if name not in bad]
    if not bad:
        return f"Pass: all {len(checks)} checks of {held['name']} pass ({listed(good)}).", True, checks, held
    lead = f"Fail: the {listed(list(bad))} check{'s fail' if len(bad) > 1 else ' fails'} for {held['name']}: {'; '.join(bad.values())}."
    return lead + (f" The other checks pass: {listed(good)}." if good else ""), False, checks, held


def listed(names):
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
