# Contributing

You need [uv](https://docs.astral.sh/uv/) and git.

```sh
bash scripts/gate.sh    # tests and lint; run it before every pull request
```

- A service is one module in `servis/` of at most 300 lines. Arithmetic and connections that several services share belong in `teras/`.
- Values that may change (addresses, limits, thresholds, lists of words) belong in `config/`, words of the page in `mesej/`.
- A service has at least ten test cases in `ujian/emas/`, three of them edge cases. The expected answers come from `ukur/laluan_kedua.py` or its parts, which import nothing from the services.
- Tests do not touch the network. `skrip/rakam.py` records a source once, with its address and time.
- A new source goes into `docs/SOURCES.md` first, with its terms in its own words. If the terms do not allow the use, take another source.
- No language model in the serving code. The gate checks it.
- Figures in the README come from `rekod/`: run `uv run python skrip/readme.py`, do not type them.
- A repaired bug gets a test that fails without the repair.
- Note a decision that others will ask about in `docs/02-DECISIONS.md`.

Your contribution is licensed under the [Apache License 2.0](LICENSE), and the [Code of Conduct](CODE_OF_CONDUCT.md) applies.
