"""The local judge. Runs on a machine that holds the network's own scoring model, not on the host and not in the service.

    python hakim.py <sheet.json> <hakim.json> <scores.json> [--foundation]

The sheet comes from `ukur/helaian.py`. Every text is built with the kit's own template and scored with the foundation; when the sheet names
an adapter that is active on the family, its weights are added first, because that is what the node would use. `--foundation` ignores adapters.
Only torch, transformers and safetensors are needed, so this file is sent alone with the sheet.
"""
import argparse
import hashlib
import json
import pathlib
import sys
import time
import urllib.request

PLACES = {"attn.query": "attention.self.query_proj", "attn.key": "attention.self.key_proj", "attn.value": "attention.self.value_proj",
          "attn.out": "attention.output.dense"}  # name in a lora-v2 package -> name in the PyTorch model
KINDS = ("ours", "good", "bad")


def fetch_adapter(adapter, cfg):
    """The package from its public address, kept under its on-chain hash."""
    path = pathlib.Path(cfg["adapters"]) / f"{adapter['hash']}.safetensors"
    if not path.is_file():
        if not adapter["url"].startswith("https://"):
            raise ValueError("the adapter address is not https")
        ask = urllib.request.Request(adapter["url"], headers={"User-Agent": "gantang/0.1"})
        with urllib.request.urlopen(ask, timeout=60) as reply:
            data = reply.read(cfg["adapter_bytes_max"] + 1)
        if len(data) > cfg["adapter_bytes_max"]:
            raise ValueError("the adapter is larger than the network allows")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return path


def deltas(meta, tensors):
    """{parameter name: tensor to add} plus the head that replaces the classifier. A name this file does not know is an error."""
    scale, pairs, head = float(meta["alpha"]) / int(meta["rank"]), {}, {}
    for name, tensor in tensors.items():
        if name in ("head.weight", "head.bias"):
            head["classifier." + name.removeprefix("head.")] = tensor.T if name == "head.weight" else tensor
            continue
        _, layer, *target, part = name.split(".")
        pairs.setdefault(f"deberta.encoder.layer.{int(layer)}.{PLACES['.'.join(target)]}.weight", {})[part] = tensor
    # A is stored as (in, rank) and B as (rank, out): the transpose of what PyTorch adds to a (out, in) weight.
    return {name: scale * (pair["A"] @ pair["B"]).T for name, pair in pairs.items()}, head


class Judge:
    def __init__(self, cfg):
        import torch
        from transformers import AutoModelForSequenceClassification

        kit = pathlib.Path(cfg["kit"])
        sys.path.insert(0, str(kit))
        from float_runtime import train_adapter

        self.torch, self.kit, self.cfg = torch, train_adapter, cfg
        base = kit / cfg["base"]
        self.tok = train_adapter.load_foundation_tokenizer(str(base))
        self.model = AutoModelForSequenceClassification.from_pretrained(str(base), num_labels=2, torch_dtype=torch.float32, attn_implementation="eager").eval()
        self.own = {}

    def wear(self, path=None):
        """Put the foundation back, then add an adapter if one is given."""
        held = dict(self.model.named_parameters())
        with self.torch.no_grad():
            for name, tensor in self.own.items():
                held[name].copy_(tensor)
            self.own = {}
            if path is None:
                return
            from safetensors import safe_open
            with safe_open(str(path), "pt") as package:
                add, head = deltas(package.metadata(), {name: package.get_tensor(name) for name in package.keys()})  # noqa: SIM118
            for name, tensor in [*add.items(), *head.items()]:
                if held[name].shape != tensor.shape:
                    raise ValueError(f"{name}: {tuple(tensor.shape)} does not fit {tuple(held[name].shape)}")
                self.own[name] = held[name].clone()
                held[name].copy_(held[name] + tensor if name in add else tensor)

    def scores(self, texts):
        """logit(right) - logit(wrong) for every text; texts of similar length share a batch."""
        ids = [self.tok(text, truncation=True, max_length=self.cfg["max_tokens"])["input_ids"] for text in texts]
        order, out = sorted(range(len(ids)), key=lambda i: len(ids[i])), [0.0] * len(ids)
        with self.torch.no_grad():
            for at in range(0, len(order), self.cfg["batch"]):
                some = order[at:at + self.cfg["batch"]]
                batch = self.tok.pad({"input_ids": [ids[i] for i in some]}, return_tensors="pt")
                for i, value in zip(some, self.kit._reward(self.model, batch["input_ids"], batch["attention_mask"]).tolist(), strict=True):
                    out[i] = value
        return out


def main(argv=None):
    parser = argparse.ArgumentParser(description="Score a sheet with the network's own model.")
    for name in ("sheet", "config", "out"):
        parser.add_argument(name, type=pathlib.Path)
    parser.add_argument("--foundation", action="store_true")
    args = parser.parse_args(argv)
    sheet, cfg, started = json.loads(args.sheet.read_text()), json.loads(args.config.read_text()), time.monotonic()
    judge = Judge(cfg)
    result = {"load_s": round(time.monotonic() - started, 1), "threads": judge.torch.get_num_threads(), "services": {}}
    for name, held in sheet["services"].items():
        adapter = None if args.foundation else held["adapter"]
        judge.wear(fetch_adapter(adapter, cfg) if adapter else None)
        texts = [judge.kit.render_with_ref(row["question"], row["reference"], row[kind]) for row in held["rows"] for kind in KINDS]
        begun = time.monotonic()
        found = judge.scores(texts)
        result["services"][name] = {
            "judge": f"adapter {adapter['registration_id']}" if adapter else "foundation", "adapter_hash": adapter["hash"] if adapter else None,
            "seconds_per_text": round((time.monotonic() - begun) / len(texts), 2),
            "rows": [{"case": row["case"], **dict(zip(KINDS, (round(v, 4) for v in found[3 * i:3 * i + 3]), strict=True))} for i, row in enumerate(held["rows"])],
        }
        print(name, json.dumps(result["services"][name]), flush=True)
    result["sheet_sha256"] = hashlib.sha256(args.sheet.read_bytes()).hexdigest()
    args.out.write_text(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
