# Build log

## 24 December 2026: shared core and three pilot services

- `app.py` serves `/healthz`, `/m/<name>` and `/yaml/<file>`. Shared code in `teras/`: configuration, source client, public-address guard, reply shape, catalogue,
  question reader, document reader, exchange-rate readings, DNS look-ups.
- Pilots: `invoice-match`, `fx-midrate`, `dns-records`, with golden cases in `ujian/emas/`.
- A question made of a thousand quantities took 9 seconds of processor time in the document reader, which searched the sentence again for every figure. It now
  searches each sentence once. A test holds repetitive questions of the maximum length under 1.5 seconds.
- "10 pens" was read as ten Peruvian soles. Currency codes that are also words are now accepted in capitals only (`capitals_only` in `config/matawang.yaml`).

## 24 December 2026: invoice-match reads ordinary sentences

- "200 bolts at $1.50 total $300.00" gave an invoice total of $1.50 with confidence 0.99, because the label "total" was attached to the figure before it. The
  document reader now decides for a whole run of figures whether the labels stand before or behind them.
- Also read now: lists of payments and credits, short invoice numbers such as A-1 or 1001, several amounts that make up one invoice, fees, discounts taken off the
  total, and open balances that leave out a payment.
- `ujian/ayat-invois.json` held 246 sentences at that point, with answers worked out by hand. `ujian/test_invois.py` adds generated sentences whose answers are computed in the test.

## 24 December 2026: invoice-match stops guessing

- A review found wrong figures given with confidence 0.99, for example a stated difference added to the ledger, two equal monthly payments counted once, and a
  "6% service tax" ignored. The first new set of 78 everyday sentences gave 50 such answers.
- Read now: stated differences, equal payments in separate sentences, more names for taxes and charges, deposits and credits given as a percentage, and charges
  written after a priced line ("5 laptops at $1,200 plus $300 setup").
- Everything the rules cannot place is named and lowers the confidence (decision D9).
- `ujian/ayat-invois.json` holds 557 sentences that must be answered correctly with full confidence. `ujian/ayat-ragu.json` holds 192 sentences that may be
  read wrongly but must never be wrong with full confidence.
- The document reader looked back to the start of the question for every sentence, so 8,000 characters of "We paid $5." took over 4 seconds. It now stays inside
  the sentence, and the speed test covers this case.
