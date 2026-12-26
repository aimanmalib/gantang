"""The catalogue: which services exist, which are live, and what each one accepts."""
import importlib
import importlib.util
from dataclasses import dataclass, field

from teras.tetapan import intent_specs, reserves, services


@dataclass(frozen=True)
class Ask:
    """One request. `params` holds only the parameters that carried text."""
    question: str = ""
    params: dict = field(default_factory=dict)
    options: dict = field(default_factory=dict)

    def get(self, name):
        return self.params.get(name, "")

    def text(self):
        """The question, or the parameters written out when no question was sent."""
        return self.question or ". ".join(f"{name.replace('_', ' ')}: {value}" for name, value in self.params.items())


@dataclass(frozen=True)
class Service:
    entry: dict
    module: object

    @property
    def name(self):
        return self.entry["name"]

    def intents(self):
        return [self.entry["register"], *self.entry.get("later", [])]

    def params(self):
        """Parameters of every intent this service covers, first description wins."""
        merged = {}
        for intent in self.intents():
            for param in intent_specs()[intent]["param"]:
                merged.setdefault(param["name"], param)
        return list(merged.values())


def built(entry):
    return importlib.util.find_spec(f"servis.{entry['module']}") is not None


def _loaded(entries):
    return {entry["name"]: Service(entry, importlib.import_module(f"servis.{entry['module']}")) for entry in entries}


def live():
    """Services that are switched on and have a module. The rest of the catalogue is reported as pending."""
    return _loaded(entry for entry in services() if entry["hidup"] and built(entry))


def spare():
    """Reserves that have a module and are switched off. They are tested with the live services and answer nobody."""
    return _loaded(entry for entry in reserves() if built(entry))


def pending():
    return [entry["name"] for entry in services() if entry["hidup"] and not built(entry)]
