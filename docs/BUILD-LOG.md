# Build log

## 24 December 2026: shared core and three pilot services

- `app.py` serves `/healthz`, `/m/<name>` and `/yaml/<file>`. Shared code in `teras/`: configuration, source client, public-address guard, reply shape, catalogue,
  question reader, document reader, exchange-rate readings, DNS look-ups.
- Pilots: `invoice-match`, `fx-midrate`, `dns-records`, with golden cases in `ujian/emas/`.
- A question made of a thousand quantities took 9 seconds of processor time in the document reader, which searched the sentence again for every figure. It now
  searches each sentence once. A test holds repetitive questions of the maximum length under 1.5 seconds.
- "10 pens" was read as ten Peruvian soles. Currency codes that are also words are now accepted in capitals only (`capitals_only` in `config/matawang.yaml`).
