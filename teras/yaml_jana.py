"""Write the registration YAML of a service from its module and its catalogue entry.

    uv run python -m teras.yaml_jana <name> [<name> …] [--all] [--intents register|all]

The YAML is checked against the node schema kept in `teras/skema-yaml-nod.json` and against the rules the schema cannot express
(the same intents in the transaction, in `semantics` and on every endpoint). Each version is written once to
`rekod/yaml/<name>-v<n>.yaml` and never changed again: the public address must keep serving the bytes whose sha256 is on chain.
When the newest version already holds the same bytes, nothing is written.
"""
import argparse
import hashlib
import importlib
import json
import re
import sys
from functools import cache

import yaml

from teras import balasan, katalog
from teras.tetapan import ROOT, intent_specs, limits, registration, services

VERSIONED = re.compile(r"^(?P<name>[a-z0-9-]+)-v(?P<n>[0-9]+)\.yaml$")


class Invalid(Exception):
    """The YAML would be refused by the node."""


@cache
def schema():
    return json.loads((ROOT / "teras" / "skema-yaml-nod.json").read_text(encoding="utf-8"))


def entry(name):
    for row in services():
        if row["name"] == name:
            return row
    raise KeyError(f"{name} is not in config/servis.yaml")


def declared_params(intents):
    """Query parameters: `question` first, then the parameters of the intent specifications."""
    cfg = registration()["yaml"]
    required, optional = [], [{"name": "question", "type": "string", "intents": ["*"], "description": "The full question in plain text. Enough on its own."}]
    seen = {"question"}
    for intent in intents:
        for param in intent_specs()[intent]["param"]:
            if param["name"] in seen:
                continue
            seen.add(param["name"])
            row = {"name": param["name"], "type": cfg["types"][param["type"]], "intents": ["*"], "description": param["description"]}
            (required if param.get("required") and cfg["params_required"] == "spec" else optional).append(row)
    group = {"optional": optional}
    if required:
        group = {"required": required, **group}
    return {"query": group}


def response_fields(intent):
    """[{name, type, description}] the network reads for this intent."""
    return intent_specs()[intent]["medan"] or registration()["yaml"]["fields_without_spec"]


def schemas(intents, params):
    """input_schema and output_schema: the same parameters and fields as everywhere else in the document."""
    cfg = registration()["yaml"]
    groups = params["query"]
    declared = [*groups.get("required", []), *groups["optional"]]
    asked = {"type": "object", "properties": {row["name"]: {"type": row["type"], "description": row["description"]} for row in declared}}
    if groups.get("required"):
        asked = {"type": "object", "required": [row["name"] for row in groups["required"]], "properties": asked["properties"]}
    fields = {name: dict(about) for name, about in cfg["reply"].items()}
    for intent in intents:
        for field in response_fields(intent):
            fields[field["name"]] = {"type": cfg["types"][field["type"]]} | ({"description": field["description"]} if "description" in field else {})
    return asked, {"type": "object", "required": list(balasan.REQUIRED), "properties": fields}


def mapping(intents, path):
    """intent_mapping: the reply uses the field names and units of the specification, so every path is the name itself."""
    how = registration()["yaml"]["question_how"]
    return {intent: {"endpoint": path,
                     "input": {"question": {"from": "question", "how": how}} | {param["name"]: {"from": param["name"]} for param in intent_specs()[intent]["param"]},
                     "output": {field["name"]: {"path": field["name"]} for field in response_fields(intent)}} for intent in intents}


def build(name, intents=None):
    """The YAML document of one service as a dict."""
    row = entry(name)
    module = importlib.import_module(f"servis.{row['module']}")
    cfg = registration()
    intents = list(intents or [row["register"]])
    path = f"/m/{name}"
    size = limits()["max_question_chars"]
    params = declared_params(intents)
    asked, given = schemas(intents, params)
    return {
        "version": "1",
        "kind": "miner",
        "slug": row["slug"],
        "name": f"Gantang {name}",
        "description": f"{row['compute'][0].upper()}{row['compute'][1:]}. {module.WHY_DISTINCT} Sources: {row['sources']}. No language model runs while it answers.",
        "protocol": cfg["yaml"]["protocol"],
        "base_url": cfg["public_base"],
        "rate_limit_per_sec": cfg["yaml"]["rate_limit_per_sec"],
        "circuit_threshold": cfg["yaml"]["circuit_threshold"],
        "circuit_cooldown_seconds": cfg["yaml"]["circuit_cooldown_seconds"],
        "docs": {"website": cfg["public_base"]},
        "limitations": [{"code": "MAX_PARAM_SIZE", "message": f"question is at most {size} characters", "param": "question", "property": "length",
                         "value_num": size, "operator": "lte"}],
        "auth": {"type": "none"},
        "endpoints": [{"path": path, "external_path": path, "method": "GET", "description": module.METHOD, "intents": list(intents),
                       "params": params}],
        "input_schema": asked,
        "output_schema": given,
        "intent_mapping": mapping(intents, path),
        "semantics": {"supported_intents": list(intents), "signal_mapping": dict(cfg["yaml"]["signal_mapping"])},
    }


def check(doc, intents=None):
    """Raise Invalid with every reason the node would give. `intents` = the list the transaction will carry."""
    import jsonschema  # development dependency: YAML is written on the host, never inside the image

    reasons = [f"{'.'.join(map(str, error.path)) or 'root'}: {error.message}" for error in jsonschema.Draft202012Validator(schema()).iter_errors(doc)]
    supported = (doc.get("semantics") or {}).get("supported_intents") or []
    if not supported:
        reasons.append("semantics.supported_intents is empty")
    endpoints = doc.get("endpoints") or []
    if not any(endpoint.get("intents") for endpoint in endpoints):
        reasons.append("no endpoint declares any intents")
    for endpoint in endpoints:
        reasons += [f"endpoint {endpoint.get('path')} declares intent {intent} not listed in semantics.supported_intents"
                    for intent in endpoint.get("intents") or [] if intent not in supported]
        for group in (endpoint.get("params") or {}).values():
            for param in group.get("required", []) + group.get("optional", []):
                reasons += [f"param {param['name']} declares intent {intent} not listed in semantics.supported_intents"
                            for intent in param.get("intents", []) if intent != "*" and intent not in supported]
    mapped = doc.get("intent_mapping") or {}
    if sorted(mapped) != sorted(supported):
        reasons.append(f"intent_mapping covers {sorted(mapped)}, semantics.supported_intents is {sorted(supported)}")
    if intents is not None and sorted(intents) != sorted(supported):
        reasons.append(f"transaction intents {sorted(intents)} differ from semantics.supported_intents {sorted(supported)}")
    if reasons:
        raise Invalid("; ".join(reasons))


def render(doc):
    return yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=1000).encode("utf-8")


def folder():
    return ROOT / limits()["yaml_dir"]


def versions(name):
    """Existing versions of a service, oldest first: [(n, path)]."""
    found = []
    for path in folder().glob(f"{name}-v*.yaml"):
        match = VERSIONED.match(path.name)
        if match and match["name"] == name:
            found.append((int(match["n"]), path))
    return sorted(found)


def sha256(data):
    return "0x" + hashlib.sha256(data).hexdigest()


def write(name, intents=None):
    """Path of the version that holds the current YAML, written if it is new."""
    doc = build(name, intents)
    check(doc, doc["semantics"]["supported_intents"])
    data = render(doc)
    existing = versions(name)
    if existing and existing[-1][1].read_bytes() == data:
        return existing[-1][1]
    path = folder() / f"{name}-v{existing[-1][0] + 1 if existing else 1}.yaml"
    folder().mkdir(parents=True, exist_ok=True)
    with open(path, "xb") as out:  # x: an existing version is never overwritten
        out.write(data)
    return path


def public_url(path):
    return f"{registration()['public_base']}/yaml/{path.name}"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Write registration YAML files.")
    parser.add_argument("names", nargs="*")
    parser.add_argument("--all", action="store_true", help="every live service")
    parser.add_argument("--intents", choices=["register", "all"], default="register", help="register = the first intent only; all = with `later`")
    args = parser.parse_args(argv)
    names = sorted(katalog.live()) if args.all else args.names
    if not names:
        parser.error("name a service or pass --all")
    for name in names:
        row = entry(name)
        intents = [row["register"]] + (row.get("later", []) if args.intents == "all" else [])
        try:
            path = write(name, intents)
        except Invalid as error:
            print(f"{name}: refused: {error}", file=sys.stderr)
            return 1
        print(f"{name}: {path.relative_to(ROOT)} {sha256(path.read_bytes())} {public_url(path)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
