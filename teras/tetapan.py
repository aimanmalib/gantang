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
def words():
    return _yaml("kata.yaml")


@cache
def sources():
    return _yaml("sumber.yaml")["sources"]


@cache
def resolvers():
    return _yaml("sumber.yaml")["resolvers"]


@cache
def services():
    return _yaml("servis.yaml")["servis"]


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
def product_codes():
    return _yaml("kodproduk.yaml")


@cache
def intent_specs():
    """Specifications keyed by the leaf id used for registration (and by the family name when both are the same)."""
    specs = json.loads((ROOT / "teras" / "spek-intent.json").read_text(encoding="utf-8"))
    return {spec["intent"]: spec for spec in specs.values()}


@cache
def travel():
    return _yaml("perjalanan.yaml")


@cache
def registration():
    return _yaml("daftar.yaml")


@cache
def intent_sets():
    return json.loads((ROOT / "teras" / "set-intent.json").read_text(encoding="utf-8"))
