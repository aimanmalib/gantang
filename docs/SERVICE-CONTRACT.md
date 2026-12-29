# Service contract

Every service in `config/servis.yaml` follows this contract. The intent specifications (parameter names, field names, units) are in
`teras/spek-intent.json`, copied from the node: `GET https://devnode.telegraphprotocol.com/engine/v1/intents/<INTENT>`.

## Request and reply

- `GET /m/<name>` accepts `question` (the full question text) and the parameters of the intent specification, each one described. Both paths work:
  a free-text question alone, or the parameters alone.
- Parameter and field names are exactly the ones in the specification. Easy to miss: `hashprice` takes `block_height`, `return-window` takes
  `retailer`, `macro-print` takes `indicator`, `country`, `year`.
- The reply is always HTTP 200 JSON. It carries the specification fields and: `answer` (first sentence = the direct answer), `verdict` or `value` +
  `unit`, `method`, `evidence[] {source, url, retrieved_at}`, `confidence` (a fixed rule), `limits`, `version`.
- Missing input is a 200 reply that names the missing field. The node counts a 4xx as unanswered.
- No language model runs while a service answers. The same question gives the same numbers for the same reading of the source.
- Upstream timeout 8 s, whole request 20 s. Cache per source. `retrieved_at` is when the source was read, not when the reply was sent.
- Questions of direct calls are not stored. Only counts, codes, latency and an outline without words are.
- Questions that arrive through the Telegraph node are kept with their answers in one private file on our host, to see which forms of question score low.
  They are not published, not shared and never used as an answer. The file is deleted when the results of the event are recorded, at the latest on 31 January 2027 (D82).

## Intents scored on a field

| Intent | Parameter | Scored field | Keys asked | Tolerance |
|---|---|---|---|---|
| FX_NOW_EUR, FX_NOW_CAD, FX_NOW_SEK | `currency` | `rate`: units of that currency for 1 USD, not the inverse | EUR, CAD, SEK | 0.5 % |
| CURRENCY_EXCHANGE_CONVERT | `from_currency`, `to_currency`, `amount` | `converted_amount` | 100 USD to EUR, GBP, JPY | 0.5 % |
| WEATHER_CHECK_TEMPERATURE | `location` | `temperature_c` | London, Karachi, Tokyo | absolute, read as ±2 °C |
| CVE_LOOKUP_CVSS | none, read `question` | `cvss_score` (CVSS v3) | CVE-2021-44228, CVE-2024-3094, CVE-2014-0160, CVE-2017-0144 | 3 % |
| SSL_VERIFICATION_CERT | `host` | `certificate_valid` | google.com, github.com, expired.badssl.com, self-signed.badssl.com | exact |
| URL_SCAN_VERDICT | `url` | `safe` | www.google.com, example.com, malware.wicar.org | exact |
| THREAT_INTELLIGENCE_INDICATOR | `indicator` | `malicious` | 8.8.8.8, 1.1.1.1, 185.220.101.4, malware.wicar.org | exact |

These keys are golden cases. Their answers are computed like any other answer and are never written into the code.

## Services that connect to a host the caller names

`tls-cert`, `dns-records`, `endpoint-health`, `url-lists`, `mail-auth`, `document-seal`: public IP addresses only, ports 80 and 443, at most 3 redirects with every hop
checked again, body at most 1 MB. The SSRF tests are a gate.

## Before a service is registered

1. Ten golden cases in `ujian/emas/<name>.json`, at least three of them edge cases. The expected answers come from a second path that does not import
   the module.
2. The local judge scores our answer, one good answer and one bad answer. Pass = our answer is at or above the midpoint in at least 8 of 10 cases. For the
   field-scored intents above, every key must be inside its tolerance.
3. The source terms are recorded in `docs/SOURCES.md`, the SSRF tests pass where they apply, p95 is inside the limit, and `teras/semak_pisah.py`
   exits 0.

The three steps are one command on the host, after the release that holds the service (decision D20):
`python -m ukur.gerbang <name>... --address <wallet> --queue`. It needs the judge's scores first (`bash skrip/hakim.sh <folder> <name>...`, which keeps them in
`rekod/hakim/`), writes `rekod/gerbang/<name>.json` for each service that passes, and queues it.

If step 2 fails, fix the `answer` sentence first (direct answer, unit, date), then the logic.

Three rules for that sentence (decisions D52 and D53): it begins with the value the intent is scored on; what the service is unsure about goes into `limits` and lowers `confidence`, not into the
sentence; and a service that opens with yes or no lists the words that turn its question round in `asks_opposite` (`config/servis.yaml`).

## Registration and repair

- The YAML is generated from the module, checked against the node schema kept in this repository, and served from an address that never changes:
  `/yaml/<name>-v<n>.yaml`. The sha256 is computed from the bytes downloaded from that public address.
- Register the single `register` intent first. Dry run with `cast call`, then send. Minimum price: 0.01 test USDC.
- Tools (decision D17): `python -m teras.yaml_jana <name>` writes the YAML; `python -m teras.daftar <name> --dry-run` shows what would be sent; `teras/kitar.py`
  runs the queue every 10 minutes and `teras/pantau.py` keeps `state/status.jsonl`. Addresses and limits are in `config/daftar.yaml`.
- A rejected registration is read, fixed within 6 hours and updated on the same id. After three failures the service is withdrawn and a reserve takes its
  place.
- A reserve (`rizab` in `config/servis.yaml`, decision D60) is built and tested with the others but not served. To use one: set `hidup: true`, run the gate for it, judge its wording,
  release, then register it like any other service.
- A new YAML is tested on a copy before `updateMiner`: a rejected YAML takes down a service that was live.

## Sources

Read and allowed: GLEIF, World Bank, Energy-Charts, binlist-data, Phishing.Database, Spamhaus DROP, ECB, DefiLlama (official open API only), Open-Meteo
(non-commercial, under 10,000 calls a day). Not used: OpenPhish free feed, ERCOT, beaconcha.in. Every other source needs its URL and licence sentence in
`docs/SOURCES.md` before its service is registered.
