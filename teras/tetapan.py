"""Read the configuration files once. No value that may change lives in code."""
import json
from functools import cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _yaml(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


@cache
def limits():
    return _yaml("had.yaml")


@cache
def recording():
    return _yaml("rakaman.yaml")


@cache
def words():
    return _yaml("kata.yaml")


@cache
def sources():
    return _yaml("sumber.yaml")["sources"]


@cache
def resolvers():
    return _yaml("sumber.yaml")["resolvers"]


@cache
def _catalogue():
    return _yaml("servis.yaml")


@cache
def services():
    """The catalogue: the planned services, then every reserve that has been switched on."""
    held = _catalogue()
    return held["servis"] + [entry for entry in held["rizab"] if entry["hidup"]]


@cache
def reserves():
    """Reserves still switched off: built and tested like the others, but not served and not registered."""
    return [entry for entry in _catalogue()["rizab"] if not entry["hidup"]]


@cache
def runs():
    return _yaml("larian.yaml")


@cache
def ci_records():
    return _yaml("ci.yaml")


@cache
def ci_phrases():
    return _yaml("ci-ayat.yaml")


@cache
def telemetry():
    return _yaml("telemetri.yaml")


@cache
def currencies():
    return _yaml("matawang.yaml")


@cache
def coins():
    return _yaml("syiling.yaml")


@cache
def shares():
    return _yaml("saham.yaml")


@cache
def product_codes():
    return _yaml("kodproduk.yaml")


def intents_of(entry, every=False):
    """The intents a service is registered for: `register` first, then those of `also`. With `every`, the planned ones of `later` too."""
    return [entry["register"], *entry.get("also", []), *(entry.get("later", []) if every else [])]


@cache
def intent_specs():
    """Specifications keyed by the leaf id used for registration (and by the family name when both are the same)."""
    specs = json.loads((ROOT / "teras" / "spek-intent.json").read_text(encoding="utf-8"))
    return {spec["intent"]: spec for spec in specs.values()}


@cache
def travel():
    return _yaml("perjalanan.yaml")


@cache
def page():
    return _yaml("laman.yaml")


@cache
def registration():
    return _yaml("daftar.yaml")


@cache
def intent_sets():
    return json.loads((ROOT / "teras" / "set-intent.json").read_text(encoding="utf-8"))
