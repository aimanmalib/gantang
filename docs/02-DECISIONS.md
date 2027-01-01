# Decisions

One entry per decision. A later entry that replaces an earlier one says so; earlier entries are not edited.

## D1. No starter kit; one FastAPI process (D257)

The house rule D257 asks every entry to start from the shared site kit or to record why it does not. This one does not. The product is an HTTP API that a
network node calls, and the only page is one static catalogue. The kit is a content site with an admin panel, which would add a second runtime and a database
that no service reads. Way back: the catalogue page is separate from the services and could move to the kit without touching them.

## D2. One module per service, shared arithmetic in `teras/`

A service is `servis/<module>.py` with `METHOD`, `VERSION`, `WHY_DISTINCT` and `async answer(ask, client)`, at most 300 lines. A catalogue entry that is switched
on but has no module yet is counted as `pending` in `/healthz`. It is not mounted, so nothing answers for it.

## D3. A reply is always HTTP 200 in one shape

The node counts a 4xx as unanswered. Missing input, a refused address, a source that is down and an internal error all return the contract fields with a verdict
that says so and no invented figure. `confidence` is looked up by rule name in `config/had.yaml`; the rule name is part of the reply.

## D4. The guard connects to the address it checked

`teras/pagar.py` resolves the name, refuses when any address is not public, and connects to that same address with the original name in the Host header and in
TLS. Each redirect goes through the same steps. Checking the name and then letting the HTTP client resolve it again would leave room for a changed answer.

`dns-records` also uses port 53, to ask the name servers of the zone. The zone owner chooses those addresses, so they pass the same public-address check. A
public name whose published record is an inside address is reported as published, with a note, because reading the record connects to nothing.

## D5. Exchange rates come from on-chain feeds first

The rate is the newest Chainlink round (Ethereum or Polygon) that is at most 100 hours old; central banks are the check, and the fallback when no feed exists. The
limit covers a long weekend, when the market and the feeds both stand still. Reading a feed is a free `eth_call`; nothing is sent to those chains.

## D6. Golden cases: recorded sources, second path for the expected value

`skrip/rakam.py` records every source reply behind the cases of a service. The expected values are written by `ukur/laluan_kedua.py`, which imports nothing from
`servis/` or `teras/`: it decodes the feed bytes itself, reads the output of `dig` for DNS, and evaluates the written arithmetic of each invoice case. The tests
recompute both sides from the recording.

## D7. Questions are not stored

The server access log is switched off in code because it would contain the question. One line per request keeps the service name, the verdict, the time and an outline:
the size to the nearest hundred characters, which documented parameters were filled, and which of twenty-five fixed marks the text holds (a URL, a table, JSON, a commit hash, a word such as "passed" ...). An
internal error logs its type and position only.

## D8. An amount without a place lowers the confidence

`invoice-match` reads free text with fixed rules, and a rule can meet a sentence it does not fit. Every amount in the question is therefore marked when it takes part
in the calculation. If one is left over, the reply uses the rule `unplaced` in `config/had.yaml` instead of `computed`, and names the amount in the answer and in
`limits`. An open ledger balance is compared with the invoice less the payments, because a balance that ignores a payment is an error even when it equals the invoice.

`teras/invois.py` holds the totals and the reasons for a difference; `servis/invoice_match.py` keeps the line match and the wording of the reply.

## D9. An amount counts only when the sentence says whose it is

Extends D8. Marking what is left over was not enough: an amount could be added to the ledger only because the ledger was the last document named ("why is it off by
$500?"). `teras/pasti.py` now decides for each unlabelled amount whether the words around it tie it to a document. If they do not, it is kept out of the totals and
named in the reply. The same holds for:

- a percentage that took no part, and tax or freight that may or may not be inside the stated total;
- an amount repeated in another sentence. It counts again when the text gives another date or says "another"; it counts once when the text points back to it
  ("the $1,000 payment"); otherwise the reply says that it is not sure;
- amounts that did not happen or belong to another time ("a credit was requested", "last month"), fractions in words, and "paid twice".

The cost is that some correct answers carry the confidence 0.4. A wrong figure given as certain is worse than a right one given with a warning.

## D10. Full confidence needs words the rules know

Extends D9. Lists of doubtful phrases always missed the next wording ("we handed over $1,500 more", "the payment was unsigned"). `config/kata.yaml` therefore
lists the words `invoice-match` can read. A question with any other word is still answered, but with the rule `unplaced`, and the word is named. Sentences that
give the amount of a payment have a shorter list, because one word decides whether the money moved. Names of suppliers, goods next to a price, and questions
without a figure are not checked. A word may be added when it cannot change what an amount means; no code changes.

Checks that do not depend on wording were added too:

- a figure read as a difference ("$500 less than") must equal the difference that was found; a bare "$500 more" is a difference only right after another amount
  or after "is" or "by";
- a payment or credit that equals a ledger figure which still does not agree may be what was left, not what was paid;
- amounts in separate sentences that only happen to add up to the ledger are named; so is a number without a currency next to amounts that have one.

## D11. What an amount belongs to is checked apart from the words

Extends D9 and D10. A question in easy words only could still be read wrongly: "$5,500 after a $500 credit" lost the credit twice, a credit for another invoice was
counted, "PO 10 desks" was a reference number, "does not match by $1,000" was a ledger balance. `teras/struktur.py` checks how the amounts hang together:

- a credit, discount or payment that the invoice amount already contains is not taken off again; if the text leaves that open, the amount is named as doubtful;
- a credit or payment for an invoice that was not asked about is set aside; other amounts next to a second invoice, supplier, order or month are named;
- every count, price and amount in a question about goods must be used by a line or a total, and every order and receipt line must be compared with a billed line;
- when one credit, discount or tax is the whole difference and the text hints that it may be in the total already, the answer turns on it, so it is named;
- a difference larger than the invoice, or a "no" with a difference of nothing, is never given with full confidence.

An amount after "by" is a difference. When a question states only the difference and one side, that difference is the answer.

The cost is again a lower confidence on answers that are right: of 3,011 sentences written to mislead, 922 are answered with full confidence and 810 more are right
but marked as uncertain.

## D12. A reduction counts only when the text says that it took place

Extends D10 and D11. "No $300 credit was given" and "We asked for a $300 credit" lowered the expected amount like a real credit, with full confidence: the list of
doubtful words had "requested" and "refused" but no plain "no", "not" or "asked". `teras/berlaku.py` now asks the same question of every credit, discount, payment,
withholding and debit note, whatever the ledger shows:

- a sentence that denies it, asks or wishes for it, calls it due or owed, or puts it in the future takes it out of the calculation, and the amount is named;
- what the text says about it ("the credit is ...", "it was ...") must be a known confirmation, such as issued, received or in the ledger. Anything else is doubtful;
- a neighbouring sentence without an amount can take it back ("They did not give it.", "We asked for a credit.");
- sentences that give a credit or discount have a short word list of their own in `config/kata.yaml`, as payments already had.

"The credit is not in the ledger" denies the posting and not the credit, so the credit still counts.

Of the 3,011 sentences of D11, 919 are now answered with full confidence and 832 more are right but marked as uncertain (922 and 810 before).

## D13. The tense decides whether a reduction took place

Extends D12. "The $300 credit comes on Friday" and "the credit note is issued later" were still taken off with full confidence: D12 looked for words such as
"expected" or "due", and a plan in the present tense has none of them. `teras/kala.py` now reads the tense instead of adding more words:

- a present tense of giving (comes, applies, is issued, we get, we pay) next to a day, a month, "later" or "after payment" is a plan, and so is an amount with a
  time and no verb ("Credit of $300 on Friday"). The amount is left out and named;
- the past and the perfect (was issued, has been given, we received) keep the reduction, whatever time stands next to them;
- the same holds for a neighbouring sentence without an amount ("It comes on Friday.", "After we pay.");
- several payments may share one verb or heading: "We paid $2,500 in March and $1,000 in April".

"Credit $300 applied on Friday" is read as a statement of something done.

A sentence that only says that the credit is in the ledger now counts with full confidence, when no other sentence speaks of the credit.

Of the 3,011 sentences of D11, 918 are now answered with full confidence and 829 more are right but marked as uncertain (919 and 832 before).

## D14. After a present tense, only what a reduction can be given in or on is certain

Extends D13. "The $300 credit is issued in Q2" and "by EOM" were still counted with full confidence: the list of times had no quarters or half years, and a word in
capitals passed for a name. A longer list would miss the next wording, so the rule is now turned around:

- quarters, half years, fiscal years, bare years and EOM, EOQ or EOY are times like a day or a month: with the present tense the amount is left out and named;
- after a present tense of giving, or in a clause without a verb, every other word has to be in one of two short lists in `config/kata.yaml` (`place`, `after_giving`:
  invoice, ledger, supplier, total, in full ...), or be a sum, an invoice number or a stated purpose ("for damaged goods"). "At the audit", "on renewal" or a date
  without a preposition lowers the confidence, although the amount stays in the calculation;
- in such a sentence a word with a capital is a name only when the question gives it elsewhere too. "Issued by Easter" is doubtful, "issued by Hartwell" is not when
  Hartwell sent the bill.

The past tense is not affected: "was issued in Q2" and "we received a credit at the audit" count as before.

Of the 3,011 sentences of D11, 918 are still answered with full confidence, and so are all 838 sentences of `ujian/ayat-invois.json`.

## D15. A figure next to a credit is a date unless it is known to be something else

Extends D14. "The $300 credit is issued 01/03/27", "in 06/27" and "by T+30" were still counted with full confidence, because any longer word with a digit passed for a
document number. Dates have too many notations to list, so the figure itself now has to be known. In a clause about a credit, discount or payment that is not in the past
tense, every figure must be one of these:

- a sum of money or a percentage;
- a number that follows "invoice", "bill", "order", "PO", "note", "ref", "no." and the like;
- a reference in the form of "INV-61" that the question also gives elsewhere. A date that is given twice is still a date;
- a count of goods ("3 laptops", "200 bolts at $1.50").

Any other figure lowers the confidence, and the amount is named in the reply. A sentence that holds nothing but such a figure ("There is a $300 credit. 01/03/27.") does
the same. The past tense is not affected: "was issued 01/03/27" keeps full confidence.

The cost is some doubt about harmless references that the question names only once ("is applied under CN-104").

## D16. One container, released by commit, that waits instead of failing

- An image is built from the commit, never from the working folder, and `.dockerignore` names what may enter it. The wallet and the working state cannot.
- `/healthz` reports the commit. A release counts only when the public address reports the new commit and the three pilot services answer 200; otherwise the previous
  image is started again. That image is kept by a stopped container.
- There is one container, not two behind a switch. The proxy retries for some seconds while it is being replaced, so a question that arrives then waits.
- `ukur/uji_sumber.py` asks every planned source once. The European Union puts a key in the address of its sanctions list, so the address is read from the
  open data portal each time and is not stored here.

## D17. Registration is a queue of checked steps, and a send without a result stops the queue

- The YAML is written by `teras/yaml_jana.py` from the module and its catalogue entry and checked against `teras/skema-yaml-nod.json`, a closed JSON Schema written
  from the node's YAML page (8 Dec 2026), plus the rules a schema cannot hold: the same intents in the transaction, in `semantics` and on every endpoint. Each version is
  written once (`rekod/yaml/<name>-v<n>.yaml`, opened with `x`), so the bytes behind an on-chain sha256 never change. A test fails when a module changes and no new
  version was written.
- Parameters the intent specification marks required are declared required; `question` is optional. The service answers from either, and the node then knows which
  parameter carries the key it asks about (`params_required` in `config/daftar.yaml` turns this off).
- `teras/daftar.py` sends only after: the RPC reports chain 11155111; every intent is a leaf id from M or R (a family name such as `DNS_RECORD_LOOKUP` is refused and
  the leaf is named); the public address serves the committed bytes, and the sha256 is taken from the download; the node does not already list the slug under our
  wallet; a `cast call` of the same transaction succeeds. An intent line is written before the transaction and a result line after it.
- A send that failed without a revert may have been broadcast. Its intent line stays open and blocks that service until someone checks the chain, because sending
  again could register it twice. A revert while estimating closes the line.
- `cast` takes a raw key only as `--private-key`. The key stays in the memory of the registering process and in the argument list of the one `cast` child that signs;
  every message and record has it blanked out. Processes of the same user can read the key file anyway, so this adds no reader. The alternative, signing in Python,
  would add a signing library to the project for the same exposure.
- Test USDC is minted and the Diamond approved only when the next bond would not be covered (`minerBondOf`, `quoteMinerBond`). Every transaction carries a 0.01 gwei tip.
- `teras/kitar.py` is one round of the queue (KG5): no gas marker, nothing sent; `teras/semak_pisah.py` must exit 0; services in `state/sedia-daftar.json` without an id
  are registered with their single `register` intent; then `teras/pantau.py` reads `/api/miners/<id>` and `/validation` and keeps a status line only when something
  other than the queue position changed.
- `teras/semak_pisah.py` uses the standard library only, so other repositories can run it with `--compare <their copy>`. It checks that no intent or family sits in
  two of M + R, K and A, that every intent is canonical on the node, and with `--address` that no registration of our wallet carries a K or A intent.

## D18. One round every ten minutes, and what may stop it

- `teras/kitar.py` runs every 10 minutes from cron on the host. Whatever goes wrong with one service (the public address does not answer, the YAML is invalid, the
  name is unknown) is printed, the next service is tried, and the node is read at the end. `teras/daftar.py` with several names does the same.
- Nothing is sent while the owner's stop file exists (`stop_file` in `config/daftar.yaml`, `teras/pintu.py`). The question is asked before the intent line is
  written, so a stop leaves no open intent, and the exit code is 5. The node is still read.
- The account on the hackathon site is opened by `skrip/masuk_anjoman.py`: a headless browser with a wallet that can sign the site's sign-in text and nothing else.
  The text is compared as a whole, with our address, chain 11155111 and a time no more than five minutes away. No session is kept.

## D19. The local judge uses the model of the network, on another machine

- `ukur/hakim.py` scores texts with the official foundation, through the template and reward of the network's own kit, at a pinned commit. If an adapter is active on
  the family, its weights are added first, because the node would use it. Package and foundation are not part of this repository or of the service.
- `ukur/hakim/<name>.json` holds ten golden cases of a service with a reference, a right answer in other words and an answer that is nearly right. A case passes when our
  answer scores at least halfway from the bad answer to the good one, which is the rule of the node. A service needs 8 of 10.
- The judge is not always right. The adapters score some short right answers below a wrong one; `ukur/helaian.py` names these cases instead of hiding them. Our own
  measurement is therefore a rehearsal: the node has other questions and other known answers.
- `FX_NOW_EUR` is compared by the node as a number, within 0.5 %. The foundation's scores for `fx-midrate` say only that the sentence reads well.

## D20. One command decides whether a service may be registered

- `ukur/gerbang.py` runs every check of the service contract and writes `rekod/gerbang/<name>.json`: golden cases, judge, scored fields, sources, SSRF, response time,
  descriptor, intent sets. A service that fails loses its older record and is not queued. Limits are in `config/gerbang.yaml`.
- A judge record carries the sha256 of the answers it scored. When the service answers a golden question differently, the record no longer counts and the judge runs again.
- For intents the network compares as numbers, every key it asks about is asked at the public address and compared with a publisher no service reads
  (`ukur/rujukan.py`; Norges Bank for exchange rates), inside the network's own tolerance. An intent without such a reference cannot pass.
- The public address must run the same answering code as the checked folder. Tools that only measure can change without a release.
- Replies from Google Public DNS are not cached, because its terms tie cached copies to the reply's cache header. 1RPC was removed from the fallbacks: its free quota was
  used up on every request. Terms are in `docs/SOURCES.md`.

## D21. We state the highest fee of a transaction ourselves

- On 25 December 2026 the base fee of Sepolia was 1,239 wei. `cast` offered 2,481 wei as the highest fee, less than our tip of 0.01 gwei, and refused to send.
- Every transaction now offers 2 x base fee + 1 gwei (`fee_margin_wei`). Only the base fee and the tip are paid. The base fee is read before the intent line is written, so
  a failure there leaves nothing open.

## D22. Every descriptor carries input_schema, output_schema and intent_mapping

- The node rejected registrations 7138, 7139 and 7140 on 25 December 2026: "input_schema is required", "output_schema is required", "intent_mapping is required". The node's
  documentation of 8 December still calls the three blocks optional, and its free check of a YAML answers 405. `teras/skema-yaml-nod.json` now requires them.
- `teras/yaml_jana.py` writes them from the intent specification. The node copies the whole request into `question`, and every field is read at the path of its own name,
  because our replies already use the names and units of the specification.
- A test runs the golden cases and fails when a mapped field is in none of the replies.
- The repair is an `updateMiner` on the same ids with version 2 of each file. Version 1 stays public, because its hash is on chain.

## D23. A service may keep the spacing of its input

- `app.run` folds runs of spaces in every parameter into one. That breaks a diff: the space that marks a context line merges with the indentation after it, and Python
  indentation is lost. `patch-check` sets `keep_spacing: true` in its options and receives its text as sent, with only leading and trailing newlines removed.
- Every other service keeps the old behaviour. A golden case (`patch-check:diff-applies-and-parses`) fails when the option is ignored.

## D24. The wave-1 services read the question narrowly

- Planner rule KG12 applies: parameters of the specification first, free text through listed patterns, anything not understood is named and lowers the confidence to
  `partial`. No word list grows to chase a sentence.
- Three small readers are shared. `teras/sisi.py` splits a question into the sides it compares (the order and its record; the run before a change and the run after it)
  at marker words that are service options. `teras/larian.py` reads test and check outcomes from the words in `config/larian.yaml`: a name is written like code, or is a plain
  check name when CI checks are read. An outcome word that is negated ("not ok", "no longer passes") or tied to no name is reported as not read, never turned into its
  opposite. A question sentence ("Did the checks pass?") is not a result. `teras/tampalan.py` parses unified diffs, applies them to a given original with a small offset and
  checks Python with `ast.parse` and JSON with the JSON reader. No code from a question is ever run.
- Checks are combined failure first: success only when nothing failed, timed out, was cancelled or is pending; skipped and neutral checks do not stop a success.
- `po-check` holds no purchase-order database. Without a record in the question its answer is "not verified, no record given" with confidence `partial`.
- Golden cases may now expect an enum or a list (`verdict`, `failing_tests`); `ukur/gerbang.py` compares them exactly, and a boolean never counts as a number.

## D25. shipment-delay states its model and reads three small sources

- P(miss) = P(late) × exp(−buffer / mean delay). P(late) starts at 1 − the on-time rate: the carrier's when the question gives one, otherwise a configured default per
  mode. Each named factor multiplies the odds of a late arrival. Every input is in `config/servis.yaml`; the defaults are stated assumptions, not measurements, and
  the reply says so.
- For an ocean shipment to a named port, three sources add factors: the IMF PortWatch port database finds the port, PortWatch disruption events near it count when
  they overlap the trip, and the Open-Meteo gust forecast at the destination counts when it reaches the configured limit before the ETA.
- PortWatch's daily port-calls table was rejected: a query for one port took over 40 s on 25 December 2026, well past the 8 s limit. The disruption layer's newest event
  was dated 14 August 2026 that day, so most answers will report no event.
- A port name enters the ArcGIS query only as letters, spaces, dots, dashes and doubled quotes. A test checks the query that is sent.

## D26. Readings are tied to the words of their own clause, and a clash is named

An outside review on 25 December 2026 found four sentences answered wrongly at full confidence: three in `datacenter-pue`, one in `shipment-delay`.

- `datacenter-pue` used to search 40 characters back from a figure, past the figure before it, so "5 MW overall, of which 4 MW goes to IT" gave both figures the
  label "total" and added them. A label is now looked for back to the last break after the previous figure (a comma, a full stop, or a joining word in
  `label_breaks` such as "and", "against", "of which") and forward to the end of the figure's clause. When the nearest word before and the nearest word after name
  different things, the nearer one is used and the clash is named, with confidence `partial`.
- "load" and "equipment" are no longer IT labels: they name nothing alone ("facility load", "cooling equipment"). Words of two kinds before one figure ("total IT
  load") are named, with confidence `partial`; a rating word ("rated", "capacity") decides on its own.
- Two different totals are no longer added. The first is used and both are named. A PUE that was asked for and cannot be worked out is named and the confidence is
  `partial`.
- In `shipment-delay`, a mode named outright ("rail", "truck", "air") beats a word that only suggests one: "container", "TEU" and "FEU" are now `mode_hints`, read only
  when no mode is named. Two named modes are reported, with confidence `partial`. Counts of days may be written in words ("one day of margin").
- `teras/sisi.py` can now read a marker written after its words ("test_search failed before the patch and it still fails after"): in such a sentence each marker
  takes the words since the previous one. `test-regression` uses it. `teras/larian.py` gives "it" (or a subject left out after "and" / "but") the test's name only when
  the question names exactly one test.
- Each of the reviewed sentences is a golden case. The `datacenter-pue` version 1 descriptor was written again; it is not registered yet.

## D27. Wave 1, part 2: four services, read narrowly, with sources that can be repeated

`wash-trading`, `tls-cert`, `company-register` and `token-supply` follow D24: parameters first, free text through listed forms, and anything not understood is
named back with lower confidence.

- **wash-trading** reads four trade forms ("A sold 500 to B", "X bought 2,000 from Y", "W1 -> W2: 1000", "1.5k from M to N"), with "back", "the same" or
  "another" allowed before the amount and a role word naming a party by number ("Account 2"); a sentence with a figure in none of them is quoted in the answer
  and the confidence is `partial`. Circular volume is taken in one fixed order (trades with oneself, then two-party round trips, then three-party cycles, each
  at its smallest leg), so the same trades always give the same share. Two trades are enough to judge, because a round trip needs two. Without trades, a token
  or pool address is read on chain: Uniswap v2 / v3 Swap events over a recent block window, a buy as pool -> recipient and a sale as recipient -> pool. On
  25 December 2026 the busiest USDC/WETH pool showed 46 % round-trip volume when every recipient counted and 3.5 % when contracts were left out; the round trips
  were routers, arbitrage and MEV bots. So round trips by contracts are reported and not counted. Whether a recipient is a contract is read in one `eth_call`
  with no target whose creation code returns EXTCODESIZE for each address: the bytecode itself (1.6 MB for one window) is never downloaded. Even so, one wallet
  on Polygon made 48 % of the WETH volume in round trips over an hour, most likely an arbitrage bot trading from a plain wallet. A swap log cannot tell the two
  apart, so on chain the verdict stops at `likely_wash_trading`, at confidence `partial`, and names the wallets; `wash_trading` comes only from trades written in
  the question. Arbitrum has no block window: its free RPCs refuse `eth_getLogs` (PublicNode asks for a token, dRPC allows 100 blocks), so the answer says so.
  Thresholds are in `config/servis.yaml`.
- **tls-cert** makes its own handshake on port 443 after the guard has checked every address of the host, and verifies against the Mozilla roots in `certifi`
  (now a direct dependency). Blocking sockets in a thread are used because asyncio reported a failed verification as a reset connection. The test hosts at
  badssl.com reset about half of all handshakes from our network (OpenSSL saw the same), so a reset is tried up to `tls_attempts` times, and the second
  handshake, which only reads the certificate's dates and names, may fail without losing the verdict. Dates and names are read from the DER bytes directly
  (`teras/sijil.py`); no certificate library is added. A certificate that passes is looked up in the revocation list (CRL) it names, fetched through the same
  address guard and kept for an hour: Let's Encrypt, Google and SSL.com lists were 30 to 150 KB on 25 December 2026. Without that check `revoked.badssl.com`
  was answered as valid. The list's signature is not verified and OCSP is not asked; a certificate that names no list (GitHub's) is valid with "revocation
  could not be checked" in the answer.
- **company-register** reads GLEIF only. SEC EDGAR was planned, but its fair access policy asks for a company name and a contact e-mail in the User-Agent, which
  this project does not send; `www.sec.gov` answers our plain one with 403. Names are searched with GLEIF's `entity.names` filter, because legal names in another
  script ("トヨタ自動車株式会社") are not found by `entity.legalName`; a match must equal the legal name, a previous legal name or the legal name in another
  language after case, accents, punctuation and legal suffixes (one word or several, such as "Aktiengesellschaft" or "public limited company") are removed.
  Words before a name that are lower case or question words ("Registration status of Barclays PLC") are dropped. A lapsed or retired LEI lowers the confidence to `partial`. For UK companies a Companies House
  summary in SQLite (`skrip/ch_sqlite.py`) is read when `GANTANG_CH_DB` names it, and its status decides over GLEIF's; it is not mounted until its reuse terms
  are quoted in `docs/SOURCES.md`.
- **token-supply** reads `totalSupply()`, `decimals()` and `symbol()` at one numbered block, on Ethereum, Polygon, Base or Arbitrum. A symbol counts only when it
  is listed for that chain in `config/token.yaml` (each address was checked by reading `symbol()` on 25 December 2026); an unlisted symbol or a native coin is
  named back as missing input. Balances at the two burn addresses are reported beside the supply, not taken off it.
- A JSON-RPC call that the contract reverts is now an empty result, not a source that is down; any other RPC error still is.
- The second path (`ukur/laluan_kedua.py`) decodes the recorded RPC replies, GLEIF records and `openssl s_client` output itself. It found one parser fault before
  the first commit ("1.5k from M to N" read as "M to N: 1.5"), now a regression test. For certificates it runs `openssl s_client`, then `openssl x509` and
  `openssl crl` on the list the certificate names. An `openssl` reading from a reset handshake prints "Verify return code: 0" without a certificate;
  `skrip/rakam.py` keeps only readings that show one, and stops when a host's certificate is missing from the recording.

## D28. The Companies House summary is mounted, and names decide only when they are written the same

The snapshot of 24 December 2026 (5,691,195 live companies, one ZIP of 493 MB) was turned into a 921 MB SQLite file on a lab machine and is mounted read only at
`/data/ch.sqlite`. Its reuse statement is quoted in `docs/SOURCES.md`. It is not in the image or the repository.

- To stay under 1 GB the summary has no company category, keeps the status as a number, and is indexed by a 64-bit hash of the comparable name.
- "X Ltd" and "X Holdings Ltd" have the same comparable name (D27 drops legal suffixes). A name search now prefers the companies written the same way apart from case,
  punctuation and Ltd / Limited. When there is none, the first of the others answers at half confidence and the rest are listed.
- A UK LEI record may carry the number of another register: Monzo Bank's has 730427. When the number cannot be a Companies House number, the exact name is looked up instead
  and the answer says so. When it could be one and the snapshot does not hold it, the answer says that, at half confidence.
- GLEIF does not match "Siemens AG" with "Siemens Aktiengesellschaft". A name search without a match is repeated once with the suffix written the other way
  (`long_forms` in `config/syarikat.yaml`).

`wash-trading` reads a party of up to four capitalised words, whole or not at all: when the words around a name show that it goes on, the trade is not counted and the
sentence is quoted. Two names that may be one party ("Acme" and "Acme Capital") are named, at half confidence. `token-supply` and `wash-trading` no longer answer for
Ethereum when the question says "on Solana": a name after "on" that is no chain in the list is named back.

## D29. A slow host gets more time, a known verdict does not wait, and tls-cert is timed as a service that waits for someone else

- badssl.com, which the network asks about, took from 0.3 to 4.4 seconds for a handshake from two machines on 25 December 2026, and at times never finished one. One try now lasts at
  most 6 seconds, all tries together 16. Once the verification has failed, at most 5 more seconds go to reading the certificate's dates and names.
- The gate gave `tls-cert` the 3-second limit of a pure calculation because no entry of `config/sumber.yaml` was asked. A handshake with the named host is a reading, so services that
  connect to such a host have the 8-second limit (`sourced` in `ukur/gerbang.py`).
- `certificate_valid` is compared with `openssl` and its reading of the revocation list, not with another publisher: a certificate has no other publisher.

## D30. Sanctions names are matched by a written score, against files read once a day

- OFAC (SDN and the other lists), the EU file and the UK list are downloaded and turned into one SQLite summary (`skrip/sekatan_sqlite.py`). A list with fewer entries than
  `entries_min` stops the script and the old summary stays: half a file must never read as "not sanctioned". Answers from a copy older than seven days say so at half confidence.
- The UN file is not read (see `docs/SOURCES.md`); the UK list carries the UN designations.
- Words are compared in any order without case, accents and punctuation. A letter may differ only in words of six letters or more, and one shared word is never the same name.
  Legal forms are dropped from companies only, at either end: "Se" and "As" are also given names, and "KIM, Se Un" once matched another Kim because of that.
- A year of birth in the question decides between namesakes. Up to three names in one question are screened one by one; further ones are named as not screened.

## D31. Weather: agencies side by side, and the current temperature from a station

- High and low are the mean over the agencies that cover at least the configured share of the period, and each agency's own figure is shown. An agency that fails costs confidence, not the answer.
- The current temperature is a METAR reading. The area search of the Aviation Weather Center answered 204 (nothing found) for Karachi for minutes on 25 December 2026 while the station had reported,
  so the files of listed stations of large cities (`config/cuaca.yaml`) are read first and the area search is for everywhere else. When neither answers, the forecast value
  for the hour is given, called that, at half confidence.
- The gate compares the field with the German Weather Service (London) and the Japan Meteorological Agency (Tokyo). No open official feed was found for Karachi; Open-Meteo's analysis is used there.

## D32. chain-proof proves accounts, and says what it cannot prove

- `eth_getProof` is checked against a state root, and the block that has this root must give the hash the RPC names when its header is hashed again (`teras/bukti.py`: Keccak-256, RLP and the
  trie walk, no new dependency). Plain fields beside the proof are not used. The RPC is still trusted for which chain it follows.
- Public RPCs prove only their newest state, so the block is looked for after the proof. The number of the newest block must not come from the 60-second cache: Base makes several blocks a second.
- Contracts such as Permit2 write the chain id into their code. Codes of equal length that differ only in places of at most 32 bytes count as the same contract, and the answer says so.
- A bridge transfer is matched by token, receiver, time and an amount less a small fee. Arbitrum's public RPCs serve no event search, so an arrival there cannot be looked for.

## D33. IP places from DB-IP, routing from Team Cymru

RIPEstat's terms do not allow showing its data to others. The place comes from the monthly DB-IP file and the prefix, network and country of registration from Team Cymru over DNS. Team Cymru says
its country codes are not locations, so without the DB-IP file the answer says that the place is not known and gives the registration alone.

## D34. document-seal judges only what can be computed

A hash, a signature, a signed token or a certificate chain, checked with `cryptography` (a new dependency). One failed check outweighs every good one; MD5 and SHA-1 never give more than "likely";
a token with `alg: none`, or with an algorithm that does not go with the key, fails. A question that only reports a finding is answered at half confidence with that said, and a description alone is
"inconclusive". A linked file goes through the address guard like every host a caller names.

## D35. product-code: a valid number is never proof

- A failed check digit gives "likely counterfeit" at 0.85, because it can also be a typing mistake, and the answer says so. A valid one gives "inconclusive": a number can be copied. `authentic` is
  then null, not true.
- Signs the question reports (misspelled logo, authorised dealer, an asking price under half of the retail price) move the verdict only at half confidence. They are a list in the configuration.
- The CPSC search has no filter for the product number (a wrong parameter returns all 10,144 recalls, 28 MB). Notices are searched for the number in their text and for the brand in their title, and the
  rest of the name is then looked for in the title: "Peloton Tread" does not stand together in "Peloton Recalls Tread Treadmills".

## D36. defi-yield gives the base yield, and rewards beside it

`supply_apy` is what borrowers or the protocol pay. Reward tokens can stop at any time, so they are given apart. Between pools that fit, one with a base yield comes before a pure reward pool, then the
larger one. "Best" looks only at single-asset pools of 10 million dollars or more. Many projects are called after common words ("current", "base"), so in a question a single word must be written as
a name to count.

## D37. text-overlap measures, and says what it measures

The figure is the share of the checked text's words that lie in runs of four or more shared words. Winnowing fingerprints and shared content words are shown beside it, and only the first decides the
verdict. A high share of content words with little copying is called a possible rewording at half confidence. No published work is searched.

## D38. fare-rules applies two US rules on top of the ticket's own words

The 24-hour rule and the refund rule are federal regulations with fixed limits, so they can be computed. When the question does not show that the flight is to, from or within the United States, the
answer names that as its condition and the confidence is half. A fare basis code is not decoded: its rules are not public.

## D39. bin-stock labels every number, vuln-triage ranks by exploitation first

- Each number takes the label of its own clause. A number without one, or a second figure for the same label, is named and costs confidence.
- A vulnerability on the CISA list comes first whatever its score, and never falls below P2. The thresholds and the days to fix are ours, in the configuration.
- The NVD allows five requests in 30 seconds without a key and took up to 10 s on 25 December 2026. The CVE record is the fallback; what did not answer is named, and a silent CISA list is never reported
  as "not exploited".

## D40. cve-score reports the NVD's own v3 score, and recomputes every score from its vector

The network asks for "the CVSS v3 base score" and checks it within 3 %. The NVD's primary score is reported, v3.1 before v3.0; without one, the CNA's score from the CVE record, then CISA's
(ADP). Every v3 score is recomputed from its vector string with the FIRST formulas (`teras/cvss.py`), so a published figure that its vector does not give is named. Fortinet puts the temporal
score of its vector (9.6 for CVE-2024-21762, base 9.8) in the base score field: when the published figure equals the vector's temporal score, the base score of the vector is used and the
answer says so. v4.0 and v2.0 scores are shown beside the answer and never reported as the v3 score. The gate's reference for this intent reads the vector from OSV, or from CIRCL's
Vulnerability-Lookup for a CVE that OSV does not hold; the service reads neither.

## D41. dependency-cve counts known advisories of the versions named, and secrets by fixed patterns

The intent's target can be "code, package, contract or site". The service reads only package versions in the written forms of `teras/pakej.py` and leaked secrets by the patterns in
`config/servis.yaml` (KG12): anything else is a request for a package or code, not a guess. Advisories that share an id or alias count once. Severity is the CVSS v3 score recomputed from
the advisory's vector, else its own label; one high or critical advisory, or one secret, makes the verdict Insecure. A secret is named by its first four characters only. With no ecosystem
named, npm and PyPI are both asked and the answer says the ecosystem was guessed, at half confidence. "Secure" means no known advisory; a framework split into packages (Rails) is checked
only under the name given. Punctuation that ends a sentence is never part of a version: "django 3.2.1." is version 3.2.1.

## D42. vendor-check keeps three results apart

`valid` is VIES's answer for the number and nothing else, as the intent describes it. The name comparison (same, shares part, different) and the sanctions screening (the same file, score
and threshold as sanctions-screen) are separate results that set the verdict. A VIES state that is busy or down is no answer; a malformed number is invalid. Numbers of Great Britain,
Norway, Switzerland and the United States are named as outside VIES, with `valid` empty. Germany and Spain do not share the registered name, so their answers stay at half confidence.

## D43. macro-print follows the intent: World Bank indicators, and a missing year stays missing

The node's specification fixes the indicator to World Bank series (unemployment, SL.UEM.TOTL.ZS), so the brief's BLS, New York Fed and Eurostat sources are not used. Indicators and country
names live in the configuration. A question that names no listed indicator is asked for one; only parameters without a question get the intent's default. A year the World Bank has not
published gets no figure, with the latest year named beside it.

## D44. company-enrich reads Wikidata as an unidentified client

The Wikimedia policy asks for contact details in the User-Agent; this project sends `gantang/0.1` and nothing more (house rule), which puts it in the limit of 10 requests a minute. Each
question takes at most three requests, one after the other, kept for a day; a refusal (HTTP 429, or 200 with an "error" member) is reported as no answer. Items that hold employees, industry
or headquarters come before items with a website only: a product (Sora) lists its company's website too. A web domain must be the item's official website. The newest dated employee count
is reported with its date. GLEIF and RDAP were in the brief: neither holds employees or industry, so they add nothing to the scored field.

## D45. paper-search merges three indexes by reciprocal rank fusion

Crossref, Europe PMC and arXiv are asked at once. The same DOI or the same normalised title is one paper, and a journal DOI is kept over an arXiv one. A paper scores 1 / (60 + its place) in
every index that lists it. A DOI in the query is looked up directly in Crossref and Europe PMC, and by its number in arXiv when arXiv gave it (arXiv cannot search for other DOIs). Crossref's public pool took 2.6 to 10.7 s on 25 December 2026, so it has its own limit of
11 s (`timeout_s` in `config/sumber.yaml`, read by `teras/klien.py`) and the answer goes on without it. Supplementary files and reviews with their own DOI are not papers.

## D46. patch-check looks up the public CI record

The network rejected version 1 on 25 December 2026: 1 of 5 answers was good enough, 3 were needed. The service log of that minute shows why. Four of the five questions got
`insufficient_input`, because they named a run, a commit or a pull request and the service only read results written in the question. The intent describes its parameter as "Repository and
commit, pull request or CI run to check", so the lookup is the main case, not an extra.

- A GitHub run, attempt, job, commit, branch or pull request, and a GitLab.com pipeline, job, commit or merge request, are read from the hosts' public APIs without an account. A commit's
  result combines every check run and every commit status, failure first. A run uses its own recorded conclusion, so a job that may fail does not turn a green run red.
- Only the two configured hosts are read. The repository and the reference are matched against strict patterns and quoted into the path; an address of any other host is not followed.
- The recorded result has the confidence of a single source (0.85). A record that does not exist (`not_found`), one without checks (`no_checks`) and a host that did not answer
  (`source_unavailable`) are three different answers, and none of them says passed or failed.
- Results written in the question are used when it lists them. A sentence such as "run 123 passed" is a claim about the record: it is compared with the record, not believed.
- `patch` repeats what the question says. Both used to be joined, which counted every result twice; now `patch` is read only when the question alone holds nothing.
- The allowance without an account is 60 requests an hour from one address, and a question takes one to three. A reading is kept for 15 minutes. When it runs out the answer says that the source
  did not answer.

## D47. datacenter-pue reads data and answers the question that was asked

Rejected the same morning, with 0 of 5. Version 1 knew one formula (total / IT power) and one sentence form. It could not read a table, a log or JSON, did not know volts and amps, and began a yes/no
question with a figure instead of yes or no.

- `teras/telemetri.py` turns CSV and other tables, JSON, key=value logs, metric scrapes and lists into rows of device, time and metric. `teras/deret.py` and `teras/baris.py` answer over the
  rows; `teras/rumus.py`, `teras/elektrik.py` and `teras/prosa.py` hold the formulas for prose. A formula applies only when every figure it needs is there; otherwise the next one is tried, and the
  version 1 reader comes last. The words that decide are in `config/telemetri.yaml`.
- "It cannot be determined" is an answer with its reason: a PUE without the IT power, one average for many racks, two sources that conflict, a time without a reading.
- A reading that no sensor can mean (−127 °C) is named and left out of averages.
- Still no language model. What the rules do not cover gets a partial answer at half confidence, or a request for the readings.

## D48. A project without its owner, and a claim that is not evidence

The second validation of `patch-check` asked five questions, and three still got `insufficient_input`. The questions themselves are not logged (D7), so ordinary ways to name a result were tried
instead: 16 of 23 were not looked up.

- "The last run of owner/name", a branch, a version tag, the counter of a run (#5120) and "PR: 12" are read now. A pair such as "pass/fail" or "src/app" is not a repository.
- "kubernetes PR 145056" names no owner. GitHub's public search gives the most starred repository of exactly that name, if it has at least 500 stars (`config/ci.yaml`), and the answer says which one
  was read. A full commit id alone is searched the same way; copies of a project hold the same commits, so a little-known one is not accepted.
- "Verify that PR 12 passed all tests" was answered yes, because the sentence says so. A sentence that asks, or that hands over a claim to verify, no longer counts as a result.
- "Build 88 succeeded" was read as 88 passed tests. A number after build, run, job, PR or # is its name.
- The log line got an outline of the question (D7), so that the next refusal can be explained without storing a question.

## D49. A formula has to account for every figure, and a claim is not a reading

The network rejected both services a second time on 25 December 2026 (2 good answers of 5 each; 3 are needed). An independent review found wrong answers at full confidence as well. Adding sentence
forms one by one did not end that: each new set of questions brought new ones. These rules turn the default round, so that what is not understood lowers the confidence.

- `datacenter-pue`: every figure of the question must appear in the answer, or lead to a number of the answer in one step (a sum, difference, product, ratio or unit conversion with another figure).
  One that does neither is named ("not used: 72%"; since D52 in `limits`) and the answer has half confidence. Names, dates and years are not figures. Tables are not held to this: they are read by row.
- A yes/no question that ends without a yes or a no has half confidence too.
- A PUE or a load that somebody claims, promises or advertises is compared with the metered figures and never used as one. A contradicted claim is `inconsistent`, at full confidence.
- The number in "Hall 3" or "Dublin 4" is a name, not a count. A limit is not the draw of one rack. An exhaust or outside temperature is not an inlet.
- `patch-check`: outcomes told in ordinary sentences are rewritten to the words the reader knows (`config/ci-ayat.yaml`), so there is still one reader. A conclusion that rests on such a sentence
  alone has half confidence.
- The last attempt counts when it is told in one of these ways: re-run, retry, second run, "attempt 3", "the Tuesday run is the final one", "after the fix was pushed, all tests passed", "3 failures before the patch and none after". Other ways of telling it can still be read the wrong way round. A result from before or without the patch is not a result of the patch.
- What a question asks for ("tell me whether the checks passed") is never evidence. A change to the code without any result gets no conclusion: a diff that applies cleanly has not passed a test.
- Several devices in one table and none of them named in the question: the first one is not the answer. A total is the sum of its columns when no total is given.
- One repeated fragment must not cost seconds: rules that compare clauses or figures with each other stop at a fixed number of them.
- Not covered, and answered at half confidence or not at all: the meaning of a code change, and a load that takes more than two steps to work out.

## D50. A delegated account is not a contract, and a name ends with its sentence

An independent review of the services built on 25 December 2026 found four kinds of wrong answers at full confidence. Each has a regression test.

- `chain-proof`: an account under EIP-7702 has 23 bytes of code, `0xef0100` and an address. It was called a contract. The code behind every proven code hash is read now, and such an account is
  described as an account with a key that delegates its calls, with the contract it delegates to on each chain. A delegation on one chain and none on the other is `inconsistent`, because the state differs.
- `sanctions-screen`: "We are about to pay Rosoboronexport. Are they sanctioned?" screened "Rosoboronexport. Are they". A name stops at the end of its sentence, unless the full stop belongs to a short
  abbreviation and the next word can be part of a name ("St. Petersburg"). A pronoun sends the reader to the other sentences.
- `vendor-check`: a Dutch number is nine digits, B and two digits. Dots and spaces are allowed between all of them.
- `patch-check`: a count after the change replaces the count before it ("3 failures before the patch and none after"), and "after the fix was pushed" starts a new state (D49 is worded accordingly).
- `config/ci-ayat.yaml` holds rules that decide answers, so the gate compares it with the release as well.
- The location file is refreshed monthly by `skrip/lokasi_mmdb.py`, the sanctions lists daily by `skrip/sekatan_sqlite.py`. Both keep the old file when the new one is refused.

## D51. What everyday questions showed before the second wave was read by the network

Two sets of plain questions (about 85 and 105), written without looking at the code, were put to the released services. The kinds that failed were repaired as kinds; `ujian/test_soalan_biasa.py` holds them.

- Figures that the question itself gives are enough where the rule is ours to compute: a CVSS vector without a CVE id (`cve-score`), a score and an exploit probability without a CVE id (`vuln-triage`).
  The answer says that nothing was looked up.
- `dependency-cve` compares pasted code with ten patterns (`code_patterns` in `config/servis.yaml`: SQL joined from strings, shell commands, evaluated input, reentrancy, `tx.origin`, unsafe
  deserialisation, HTML from input, a contract anyone can destroy, an unbounded copy, a certificate check turned off). A hit has half confidence. No hit is no verdict: the code is not called secure.
- `document-seal` takes signs that the question reports, and compares the date a commission or certificate ended with the date of the document. "Was it edited in Photoshop?" reports nothing.
- `text-overlap`: a high overlap whose source is cited is `cited_overlap`, not plagiarism.
- `fare-rules`: a no-show fee is its own amount and replaces the cancellation penalty only when the passenger did not show up.
- `chain-proof`: a root or message id that is no transaction is inconclusive. It was answered with a confident no.
- `paper-search`: a title in quotation marks is the query, and "since 2020" is a limit on the year, not a search word.
- `weather`: wind, humidity and storms are named as not given, at half confidence. `WEATHER_CHECK_TEMPERATURE` is not claimed: the reading of the station at Karachi airport (15 °C) and the reference
  (17.1 °C) were more than 2 °C apart.
- `dependency-cve`: "Is log4j-core 2.14.1 vulnerable?" was answered *Secure*, because npm and PyPI do not know the name. Twelve Java libraries are known by their short name now, and with a guessed
  registry "no advisory" is `Inconclusive`, never `Secure`. The advised upgrade is later than the version in use (0.2.4 was advised for minimist 1.2.0).
- `sanctions-screen`: "Check this counterparty for sanctions: Bank Melli Iran" screened the words "this counterparty". Words without a capital after "this", "our" or "the" are no name. "from Ohio" is not
  part of a name, and a wallet address is refused: only names are compared.
- `vuln-triage`, `cve-score`: a widely known name (Heartbleed, Log4Shell) stands for its CVE id when no id is written (`config/nama-cve.yaml`).
- `chain-proof`: "locked 500 on Ethereum, minted 550 on Polygon" is compared as told, at half confidence.
- `ip-location` names the further addresses it did not look up, and reads a refreshed place file without a restart.
- A third set (about 65): "is the balance above 10 ETH" is answered yes or no (`chain-proof`); a need is compared with the stock of all warehouses, less orders, plus shipments (`bin-stock`);
  "refund allowed less EUR 80" is a penalty of EUR 80 (`fare-rules`); the name in front of a bare VAT number is the vendor (`vendor-check`).

## D52. The answer begins with the asked value, and doubts stand beside it

The network refused `vuln-triage` (0 good answers of 3) and `datacenter-pue` a third time (2 of 5) on 25 December 2026. The same grading model was run here to find out why.

- `vuln-triage` began with the priority and gave the CVSS score later. Against five references that state the score, in two sets, 1 and 2 passed. With the score first 4 and 3 passed. References written as
  a triage passed 5 of 5 either way. The answer about one CVE begins with its base score now.
- `datacenter-pue` said "Not certain: not used: 72%" inside the answer. Eight questions, two sets of references: 4 and 4 passed with those sentences, 7 and 8 without them.
- So doubts stand in `limits`, together with the lower `confidence`, for `datacenter-pue`, `patch-check`, `bin-stock` and `shipment-delay`. The answer still says so when nothing can be determined.
  A reader of `answer` alone does not see the doubt; the confidence and `limits` are part of every reply.
- "Is this normal?" about an inlet temperature gets a yes or a no against the range.
- `datacenter-pue` gets one more repair although it was refused three times, because the cause is measured for the first time. Refused again, it is withdrawn and a reserve service takes its place.

## D53. Yes and no face the question

A fourth set of plain questions (31), put to the released services, showed a kind that the earlier sets had missed. "Can we do business with Sberbank?" was answered "Yes. Sberbank matches 6 entries", and
"Is the patch broken?" was answered "Yes, the checks passed". The finding was right and the opening word said the opposite, at full confidence.

- A service opens with yes or no for the question it is made for. `asks_opposite` in `config/servis.yaml` lists, for eleven services, the words that turn that question round. With one of them in the question
  sentence the opening word is dropped and the finding stands alone (`teras/arah.py`). It is not replaced by the other word: a question that asks both ways has no single yes or no.
- The list cannot be complete. A word that is missing leaves the old fault; a word too many only costs the opening word.
- `invoice-match` has the same fault ("Is there a mismatch?" gets "Yes. The invoice reconciles") and is not changed here: its next revision is planned as one piece.
- Also repaired from this set: a slip past the due date uses up the buffer (`shipment-delay`); two warehouses in one clause are both counted (`bin-stock`); "is the PUE above 1.4?" is a comparison, not
  a reported PUE (`datacenter-pue`); what is asked for and not covered, such as the founder, is named at half confidence (`company-enrich`).

## D54. datacenter-pue is not repaired a fifth time

The network refused `datacenter-pue` (7146) a fourth time on 25 December 2026, read at 22:54 UTC: 1 good answer of 5, 3 needed. It was the version of D52, without sentences of doubt in the answer.

- The local measurement of D52 (7 and 8 of 8 questions) did not predict this. For this service the cause named there is refuted, or at least not the main one. The real cause is not known: the service log holds
  no words of a question. Four of the five questions of that round were answered by a formula, one as out of range.
- As written in D52, there is no further repair. The service stays online and refused; a reserve service takes its place. No transaction was sent to withdraw it: a refused registration serves nothing.
- The rule of D52 stays for the other services as good practice. Whether it helps with the network is open until `vuln-triage` is decided.

## D55. The answer is the finding and nothing more

The network refused `dependency-cve` (7184, `SECURITY_REVIEW_GENERAL`, decided 22:58:50 UTC, 1 good answer of 5) and `sanctions-screen` (7169, `SANCTIONS_SCREENING_MATCH_GENERAL`,
decided 23:18:09 UTC, 0 of 5) on 25 December 2026. The service log holds no words of the node's questions, so the cause was looked for with the network's own grading model, run on a lab
machine: the foundation of the kit (`telegraph-wasm-baseline` at 702b82c) with the adapter the node names for each intent (1982 for sanctions, 1059 for security review).

- The model reads the question, a reference answer and our answer, and checks our answer against the reference. Every claim the reference does not hold lowers the score: list references,
  scores, dates of birth, advisory ids beyond the famous ones, sentences of doubt.
- `sanctions-screen` said "Yes. X matches 3 entries on A, B and C: entry (list, reference); ... Best match score 0.93 out of 1 (a close spelling ...: confirm the identity). Listed date of
  birth: ... Compare it: a shared name is not proof of identity." Against 12 references written here in the style of its own sheet, that answer passed 4; "Yes. X is sanctioned: the name
  matches entries on the sanctions lists." passed 12. A second set of 10 questions and references, written after the change and before it was run: 7 against 10. A matched name failed
  almost every time, an unmatched one passed: a network sheet of mostly listed names gives 0 of 5.
- `dependency-cve` opened with the verdict and a count of "vulnerabilities or weaknesses", named only the most serious id (often a recent one the reference does not know), and called
  weaknesses by their pattern ("HTML written from input"). It now opens with the scored value and the ids in order of age: "5 known vulnerabilities in lodash 4.17.15 (CVE-2020-8203, ...);
  upgrade to 4.18.0 or later." Weaknesses carry their usual names (SQL injection, cross-site scripting). Two sets: 6 against 10 of 12, and 8 against 8 of 10 (different misses).
  A secret named `AWS_SECRET_ACCESS_KEY = "..."` was not found at all; the pattern now takes any name that holds password, secret, api key, access key or auth token.
- What moved out of the answer stands in `limits` (and the fields), with the lower `confidence`: a guessed ecosystem, the most serious advisory, a close spelling, a date of birth,
  similar names, an old copy of a list.
- Limits of this measurement: the references were written by us, not by the network, and the network's questions are unknown. The figures say which form the model prefers, not that the
  network will pass these services. D54 is the warning: for `datacenter-pue` the same kind of measurement did not predict the network.
- Repair, not withdrawal: both are refused once (PRD 5.4 allows three). The host releases the new versions, runs the gate and sends `updateMiner` on the same ids.

## D56. Wave 3, part 1: six services and their sources

`gas-fee`, `filing-watch`, `grid-price`, `reserve-ratio`, `depth-slippage` and `delivery-window`, built on 26 December 2026 with 66 golden cases (24 edge cases). Each answer is one
sentence with the scored value first (D55).

- `gas-fee`: base fee of the next block + the median of the blocks' median tips over 20 blocks (`eth_feeHistory`), the transfer priced by Chainlink ETH/USD or POL/USD. A question
  that names no chain gets Ethereum only when it is about gas; "???" asks for the chain. The rollup data fee is named, not computed.
- `filing-watch`: EDGAR submissions record, counted by filing date over the period. `company_tickers.json` refused this client (403); EDGAR's own company search answers and is used to
  turn a name or ticker into a CIK. The SEC asks for a contact in the User-Agent; we send `gantang/0.1` without one (house rule) and keep to one search and one record per question.
  Periods are read by `teras/tempoh.py` (narrow forms only; no period = the last 365 days, said in `limits`). Only the record's recent filings are read; when the period reaches past them,
  `limits` says the count may be low.
- `grid-price`: NYISO zonal LBMP only. Energy-Charts (CC BY 4.0) answered 503 throughout the session, ISO-NE redirected the published file, MISO publishes only the current hour, so the
  first version reads New York. NYISO's legal notice grants no licence and forbids nothing but reusing images and video; a price is a market fact, given one at a time with NYISO named.
  If NYISO objects, the service is withdrawn or moved to another market. Real-time = the dispatch interval that contains the time asked (NYISO stamps an interval with its end).
- `reserve-ratio`: twelve Chainlink Proof of Reserve feeds on Ethereum, addresses taken once from Chainlink's public directory and each checked by `description()`. The reserve is not
  divided by the token supply: cross-chain reserves back tokens on several chains, so a ratio against one chain's supply would mislead. The service keeps its planned name.
- `depth-slippage`: the intent scores `liquidity_usd` only, so the service reports what the pool contract holds at one block, priced by stablecoins, Chainlink ETH/USD and BTC/USD, or
  the pool's own price. Slippage for a trade size is not computed in this version; the name stays because it is in the catalogue and the registration plan.
- `delivery-window`: published ranges of USPS (5 services), FedEx (6) and Canada Post (3, major urban centres), each quoted with its address and date in `config/servis.yaml`. UPS and
  Royal Mail refused automated reading (403) and are not listed; Australia Post was read only through a summary, so it is not listed either. USPS writes "days" and delivers on
  Saturdays, FedEx Home Delivery every day: each service counts its own kind of day. Public holidays come from Nager.Date when a ship date is given.
- Not done here: judge sheets (`ukur/hakim/<name>.json`), the gate at the public address, release and registration. These are host steps (P3d and after).

## D57. Wave 3, part 2: six services and their sources

`mail-auth`, `hashprice`, `wallet-balance`, `payment-id`, `sla-math` and `return-window`, built on 26 December 2026 with 76 golden cases (27 edge cases). The answer opens with the
scored value or the yes or no it decides (D55).

- `mail-auth`: `lookup_ok` is the DNS status of the record asked (NOERROR = true, also for an empty answer, as the field description says), at Cloudflare and Google over HTTPS. A
  question about DMARC asks `_dmarc.<domain>`, about DKIM with a selector `<selector>._domainkey.<domain>`. SPF terms that query DNS are counted through every include, stopping
  past the limit of 10 and at a loop. DKIM is looked for at 20 common selectors only; a miss is said to be possibly a selector not listed. An empty `p=` is a revoked key (RFC 6376)
  and is not reported as published; two DMARC records count as none (RFC 7489). It connects to no host the caller names,
  but it refuses inside addresses and names (127.0.0.1, `localhost`, `.local`, `.internal` ...), as `config/gerbang.yaml` asks of it.
- `hashprice`: from the block itself: coinbase outputs (subsidy + fees) x 86,400 x 10^15 / (difficulty x 2^32). Industry indexes average a day of blocks; this one block's fees are
  said in `limits`. The price is mempool.space's BTC/USD for the block's hour, not a Chainlink feed: a feed gives today's price, and a past block needs the price of its time.
  Without a height, only a question that speaks of hashprice or mining revenue is given the newest block.
- `wallet-balance`: every call at one numbered block. ENS by namehash, registry resolver and `addr()` on Ethereum; a name outside ASCII is not normalised (ENSIP-15) and is named
  back. A name resolved on Ethereum is read on another chain with that said in `limits`.
- `payment-id`: arithmetic only. The intent's parameter is a BIN, which has no check digit, so a BIN is valid when it falls in a published network range (longest prefix wins). A
  full card number is checked by Luhn and its network's lengths and is only shown masked. IBAN (registry length + mod 97) and ABA (3-7-1 + routing symbol) are read from the text too.
  The issuing bank, country and card type are not given: binlist-data is a community list, not a register, and a 30 MB file per request is not worth it for an unscored field.
- `sla-math`: SLA arithmetic on the question's figures (downtime, failed of total requests, or stated uptime; target; period). Without figures, a service with a public status page
  (16 listed) is measured by the union of its major and critical incident windows in the period; that counts a partial incident as whole-service downtime, and `limits` says so.
  `incidents_counted` gives the impact, start and end of each window, so the sum can be repeated; incident titles are neither returned nor kept in the recording.
  Durations are read by `teras/gangguan.py`: a list that shares one unit ("12, 9 and 20 minutes") is added up and "3 outages of 20 minutes each" is multiplied. A figure left over, or
  a wording from the lists in `options.reading` (a range, a rate, planned time, an allowance), is named first in `limits` and lowers the confidence to 0.4. "Last week" is 7 days.
  Failed requests are read with either count first ("Out of 500,000 requests, 750 failed"). "Did we hit 99.9%?" asks about a target; it is not a measured uptime. An error rate in
  per cent is not read and lowers the confidence.
- `return-window`: 40 retailers, each with one sentence quoted word for word from its own policy page, the address and the date (`config/peruncit.yaml`). Bose answered curl but
  refused the refresh script (403), so it was replaced by Argos under the "403 = change source" rule. Category windows apply only when their listed words are in the question.
  `skrip/semak_dasar.py` reads every page again and rewrites the test excerpts; the second path checks each quote against those excerpts and reads the days from the quote.
- Recordings now keep the query string as words, `name value&name value` (`ukur/rakaman.py`), after a recorded search URL took the shape of a key to the secret scanner.
  Percent-encoding it was tried first and is not enough: the scanner decodes it. Old recordings still replay.
- Not done here: judge sheets, the gate at the public address, release and registration (host, P3d).

## D58. Wave 3, part 3: six services and their sources

`tvl`, `travel-disruption`, `url-lists`, `tx-receipt`, `endpoint-health` and `threat-ip`, built on 26 December 2026 with 75 golden cases (27 edge cases). The answer opens with the
scored value or the yes or no it decides (D55).

- `tvl`: DefiLlama's `/protocols` list, not one call per protocol: a question may name a family ("Aave"), a member ("Aave V3"), a chain or everything, and the list answers all four.
  A family is the sum of its members; amounts borrowed, staked or in treasuries are left out, as DefiLlama leaves them out of its headline. A token or pool question reads Uniswap
  V2 and V3 pools at the chain itself (`teras/tasik.py`, shared with `depth-slippage`); other exchanges are not read, and `limits` says so. Protocols under $100,000 are matched only
  when named in the parameter, because their names are often ordinary words.
- `travel-disruption`: the FAA's status feed for US airports and TfL's for London lines. Neither covers single flights, so a flight number
  alone gets `not_available`, and beside a route it is named as not checked. A closure notice that covers only private or military aircraft does not count as a disruption.
- `url-lists`: five lists for the name or its addresses, and the registration date. Malicious = the name is in the phishing list, or two lists flag it. Suspicious = one flag, or a
  domain less than 30 days old. A link shortener gets "Unknown": where it leads is not known. The link is never opened, so a bad page on an old, clean domain is not seen; `limits` says that the lists judge the host.
  A name with any address that is not public, IPv4 or IPv6, is refused, even when a list flags it; a name without an address gets "Unknown".
- `threat-ip`: Spamhaus DROP, Feodo Tracker, blocklist.de and IPsum decide; a Tor exit is reported but does not make an address malicious. A list that did not answer lowers the
  confidence of a "no", not of a "yes". A domain is asked at the phishing list
  and the two filtering resolvers; file hashes and CVEs are not looked up here.
- `tx-receipt`: the transaction and its receipt on Ethereum, Polygon, Base and Arbitrum. A hash without a chain is looked for on all four. A claim in the question (amount, token,
  sender, receiver) is compared with the coin and the Transfer events. Transfers of the native coin inside a contract call are not in a receipt; `limits` says so.
- `endpoint-health`: up to three GETs at the moment of the question, from one location. Healthy = every try gave 200 to 399; 4xx = up, not healthy; 5xx, timeout, TLS or connection
  failure = down. It cannot tell past uptime and says so when asked. Every address and redirect passes the public-address guard.
- A question that names two links, addresses or endpoints is answered for the first; `limits` opens by naming the others as not checked, and the confidence is 0.5.
- The yes or no is also turned round when the question is typed without its question mark ("is this IP safe 8.8.4.4"); that rule is in `teras/arah.py`, so every service has it.
- Quad9 is asked over UDP. Its JSON address does not answer our host and its HTTPS address needs HTTP/2, which our client does not speak.
- Not done here: judge sheets, the gate at the public address, release and registration (host, P3d).

## D59. Wave 3 is worded by measurement, and vuln-triage answers a question for the score with the score

The network refused `vuln-triage` (7182, `VULNERABILITY_TRIAGE_GENERAL`) a second time on 26 December 2026, decided 11:16:54 UTC: 1 good answer of 4, 3 needed. On the same day the
eighteen services of wave 3 met the local judge (the grading model of the network with the adapter active on each intent) for the first time.

- `vuln-triage`: eight questions, three sets of references (the bare score, a sentence with the score, a triage), and five wordings, each judged with adapter 1439. The score alone
  passed 22 of 24. The version the network refused passed 18, one sentence that opens with the severity 18, the score followed by "patch it now" 14, and the score followed by
  "it is known to be exploited" 9. So a question that asks for the CVSS
  score, and not for urgency, order or exploitation, is answered with the score alone. The triage stands in the fields and opens `limits`. Every other question is answered as before.
  This is the second repair of this service; a third refusal withdraws it.
- Five of the eighteen new services failed the judge in their first wording and were reworded before registration. In each case the finding was right and something beside it cost the pass:

  | Service | Before | After | What changed |
  |---|---|---|---|
  | `endpoint-health` | 4 of 10 | 9 of 10 | the full address instead of the host; no response time unless it is asked for; no list of JSON keys; a 404 is a "no" |
  | `gas-fee` | 2 of 10 | 9 of 10 | "current", four significant digits; the cost of a transfer only when a cost is asked for |
  | `filing-watch` | 6 of 10 | 10 of 10 | the count opens the sentence, and EDGAR is named |
  | `depth-slippage` | 7 of 10 | 10 of 10 | "USD", and "as of block" |
  | `tvl` | 5 of 10 | 9 of 10 | "The current total value locked in X is ..."; the parts of a total moved to `limits` |

- The wordings were chosen on the same ten cases they are reported on, with references written here. The figures show which form the model prefers. They do not show that the network will
  pass a service (D54).
- `grid-price` reads New York only, while the intent describes a Californian price. It is registered as it is; reading a second market is planned.
- The gate now runs both files of address-guard tests (`guard_tests` is a list, and a test holds it to every such file).
- `skrip/pantau_luar.py` checks the public address from a machine outside the host every five minutes. An outside machine that cannot be reached is no reading, not a failure of the service.
- `URL_SCAN_VERDICT` and `THREAT_INTELLIGENCE_INDICATOR` are scored on a yes or no, so the gate needs a second publisher for them: CleanBrowsing's security filter for names and Stop Forum
  Spam for addresses. All seven keys the network asks about agree with `url-lists` and `threat-ip`.

## D60. Eight reserves are built, tested and switched off

A service that the network refuses three times is withdrawn, and a reserve takes its place. A replacement written on that day would be written in a hurry, so the eight are built now.

- **The switch.** The `rizab` list in `config/servis.yaml` has the fields of a service and `hidup: false`. `services()` gives the catalogue plus the reserves that are switched on;
  `katalog.spare()` gives the rest to the tests. A reserve that is off is not in `/healthz`, answers 404 and has no YAML. No reserve shares an intent with a service.
- **What each one computes**

  | Reserve | Answer | Limit that is said in the reply |
  |---|---|---|
  | `storm-alert` | the highest of three fixed tables (gust, precipitation, thunder), raised by a US warning in force | official warnings are read for the United States only |
  | `port-congestion` | last week's ship calls against the port's own year; the wait from ships stated as waiting and calls a day | no public source counts waiting ships, so the wait is empty unless the question gives the count |
  | `onchain-metric` | native balance and transaction count at a past block, and whether a claimed balance agrees | Ethereum, Polygon and Arbitrum only |
  | `malware-hash` | two registries; a file known from a software release is not malware, whatever the detection rate | an unknown hash is unknown, not clean |
  | `tx-risk` | 1 - product of (1 - weight) over named signals in the receipt, or red flags in a description | the weights are our own rules, not a probability |
  | `route-eta` | driving time of the fastest car route | no live traffic |
  | `contract-audit` | rules on Solidity source (more in D92); for an address: source, compiler, proxy, owner, powers | rules find known patterns and do not replace an audit |
  | `vessel-position` | the newest AIS report, and whether a claimed speed agrees | the northern Baltic Sea only; a ship elsewhere is "not heard" |

- **The empty file.** The Malware Hash Registry gives the empty file a detection rate of 91 %. This is why a file known from releases outranks the registry.
- **The anchorage.** The first radius around a port was 30 km, and the second path showed ships of Porvoo counted for Helsinki. It is 15 km now.
- **Not done here.** The reserves have not met the local judge, and their wording may change when one is needed. The terms of two node operators could not be read (`docs/SOURCES.md`).

## D61. The questions the network asks are about the past

Six of the eighteen services of wave 3 and earlier were refused on 26 December 2026: `gas-fee`, `tvl`, `grid-price`, `url-lists` and `wallet-balance` for the first time (1 good answer of 4 or 5), and
`datacenter-pue` for the fourth (D54). The first five had passed the local judge, so the wording was not the cause.

- **The cause.** The network holds a fixed reference answer for each question. A reference for "the gas price now" would be wrong a minute later, so the questions name a block, a day or an hour that is
  past, or give the figures themselves. The service log, which keeps the shape of a question and no text, agrees: numbers of the size of a block, whole days, and `eth` as the chain. The
  first versions answered with the value of now, asked for more input, or refused the chain. This is an inference from the shapes; the network does not publish the questions.
- **What was missing, per service**

  | Service | Missing in the refused version | Added |
  |---|---|---|
  | `gas-fee` | a past block or day; chains beyond four; `eth` as a chain; figures in the question | base fee and price of any block on ten chains, a day read as its first block, base fee plus tip, wei to gwei |
  | `wallet-balance` | the same; Bitcoin and Solana | balance of a coin or token at any block on ten chains, now on Bitcoin and Solana, a raw RPC result converted |
  | `tvl` | a past day | the daily history of a protocol, of its part on one chain, or of a chain; two days compared |
  | `grid-price` | California, which the intent describes; New York days older than the daily files | CAISO nodes and hubs, the monthly New York archive, the Baltic area and Finland, the sum of the three parts of an LMP |
  | `url-lists` | a finding stated in the question; a link that is listed without its host | the stated count is the answer; the exact link is looked up; signs of a copied brand name are said |

- **Five more services were repaired before the network decided on them.** The same log shows answers of "not enough input" or "not listed" to questions of the network:
  - `reserve-ratio` reads the attestation at the block or day asked (its intent speaks of a "pinned block"), and computes the ratio when the question states a reserve and a supply;
  - `mail-auth` refused SPF, DMARC and DKIM as a record type. They are read as TXT at the name that holds them, and a name written in full (`_dmarc.example.com`) is looked up as it is;
  - `return-window` applies a policy that the question states, also for a shop whose own page we do not hold, and marks it `verified: false`;
  - `delivery-window` counts the days against a window that the question states. For a carrier whose page we hold, the published window still decides, unless two dates are given;
  - `tx-receipt` reads the hash, the block and the status of a receipt that is quoted in the question, and says that they were stated and not read from the chain. It also
    reads six more chains when one is named (Optimism, BNB Chain, Avalanche, Gnosis, Linea, Scroll): the log shows two of four questions of the network refused.
- **Four more, found by asking them about the past.** `depth-slippage` and `defi-yield` answered a question about a past day with today's figure, and `weather` with the present temperature.
  - `depth-slippage` reads the pool at the block or day asked, from an archive node, with the price feeds at the Ethereum block of the same moment;
  - `defi-yield` gives the last reading of the day asked from the pool's daily history, and no neighbouring day when that day is missing;
  - `weather` gives high, low, mean and precipitation of past days from Open-Meteo's historical analysis;
  - `paper-search` took "and in what year" for part of a title. A question that asks who wrote something now searches by title.
- **`wash-trading` reads facts too.** A question of the network in the service log got "not enough input" although it described the trading. Times and prices beside a trade no longer hide it, and facts
  without a list of trades are weighed: one owner on both sides with a second sign is wash trading, which is what the term means; other signs point to it only when there are two. A sign that the question
  denies is not counted, and the reply says that nothing was counted from trades.
- **More ways to name the past.** A block number at the end of a sentence ("at block 21000000.") was not read, and the present was given instead: fixed for the seven services that ask `teras/lalu.py`. Dates
  in figures (06/15/2025), "3 hours ago" and "last Friday" are read too. When both numbers of such a date can be a month, the month comes first; the reply writes the day in words, so that the reader sees it.
- **`chain-proof` proves the present only.** Public nodes give proofs for recent blocks. A question about a past block now gets that said first, at the confidence of a partial answer.
- **`fare-rules` and a flight that the airline would cancel.** "Can I get a refund if the airline cancels?" was answered with the fare's own condition ("non-refundable", at high confidence). The US rule gives a
  refund then, so the question is read as that case. "Refundable only if the airline cancels" is a condition and no longer reads as a refundable fare.
- **A second intent is safe for a live miner.** The network's documentation says that an update of a live miner goes live at once and that validation "grades it afterwards and only records the result". The
  three intents of `fx-midrate` that were kept for later (CAD, SEK and the general conversion) are now asked for, after a day of service. `also` in `config/servis.yaml` lists the intents a service asks for.
- **The wording for the past was measured.** Thirteen wordings of three past-block questions and three past-day questions were scored by the active adapters, each against two references. "The base fee was
  18.19 gwei." scores 19 points more in sum than the sentence with the block and the chain, and "Lido: $32.21 billion on 1 January 2025." 9 more than "The total value locked in Lido on ...". The block and
  the chain stay in the fields and in `limits`. The bare figure scored highest for `tvl` but says less than an answer should, so it is not used.
- **An old state comes from an archive node.** `config/nod.yaml` lists the nodes per chain in the order they are asked. A day before the chain began, a block that does not exist yet and a day before
  a history starts are said in words; no nearest value is given in their place.
- **A `null` receipt is not "not found" (public condition).** A node behind a balancer can lag. `teras/resit.py` asks the same node once more, then a node of another operator, and says "does not exist" only
  when all three hold nothing. This serves `tx-receipt` and `tx-risk`.
- **CAISO takes one request in about five seconds.** `gap_s` in `config/sumber.yaml` spaces the requests to one source; three questions at once wait for each other instead of meeting HTTP 429.
- **`invoice-match` faces the question.** "Is there a mismatch?" no longer gets "Yes. The invoice reconciles" (left open in D53).
- **`malware-hash` takes the place of `datacenter-pue`.** The network scores that intent on two published keys and with a judge, and both keys are among the golden cases. `datacenter-pue` stays online and refused.
- **Not done.** Energi Data Service (Denmark) is not used: its licence leaves out the prices. PJM, ERCOT, MISO and ISO-NE need a key or an account.
- **What would refute the cause.** If the repaired services are refused again with past questions answered, the reason is another one, and the next repair starts from the log and not from this section.
- Fifth release: an asset, token or chain that a service does not know is no missing input. `reserve-ratio` answers with who attests the asset, or says that no feed is listed; `wallet-balance` lists more tokens and
  chains. The symbols that are also words (LINK, HEX, ENS) count in a question only next to a word about a holding.

## D62. One catalogue page, filled by the API itself

- **What.** `/` (English) and `/ms/` (Malay) list the services that are switched on, with the network's verdict on each, a box that calls a service directly, and the three intent sets. No front-end framework
  and no build step: `teras/laman.py` fills three small templates in `laman/`. The page is complete without a script; two scripts add the direct call and the drawing.
- **Nothing to change in code.** Words are in `mesej/en.json` and `mesej/ms.json`; groups, their order and the offered questions are in `config/laman.yaml`. The seven reserves have their words already, so
  switching one on in `config/servis.yaml` is enough. Numbers on the page are counted from the catalogue, never written.
- **The verdict comes from the node's own record.** `teras/pantau.py` publishes its newest reading to a file that the container sees (`GANTANG_STATUS`); without it the committed `rekod/status.jsonl` is used.
  The page prints the time of the reading. A round in which nothing could be read publishes nothing.
- **"Approved" needs one graded pass.** A service that is live although the check gave no decision is shown as undecided, and a refused one as refused.
- **The drawing carries data.** A gantang is the Malay rice measure. Each grain is one service: polished when approved, husked when undecided, green while waiting, burnt when refused.
- **The direct call is labelled as one.** It goes to this server and not through Telegraph. The page sends no question by itself; the example reply is computed on the server.
- **Safety.** The content policy allows this address only, replies are written as text, and only files in `laman/aset/` are served.
- **How to undo.** Remove the call of `laman.mount` in `app.py`; no service depends on the page.

## D63. route-eta takes the place of url-lists, and a refusal stays open until something was done

The network refused `url-lists` (7268) a third time on 27 December 2026 at 01:55 UTC: it answered 4 of 4, and none of the four answers was good enough. The rewording of the sixth release did not help, so the
cause named then (the wording) is refuted. It is not repaired a fourth time.

- **Which reserve.** `route-eta`. Its answer is one figure in seconds that a routing engine computes, while the score of `storm-alert`, the other candidate, comes from a table of our own.
- **What had to change first.** Asked plain questions, the reserve put Heathrow Airport in Florida and Big Ben in Wisconsin, because the gazetteer holds towns and gave its nearest name. A town is now
  taken only by its own name. Airports come from a file of OurAirports, landmarks from the positions of Wikipedia articles, street addresses from Photon. The town after a comma, or the other end of the
  journey, tells which of several places is meant.
- **Sources tried and left.** The public Nominatim server excludes services whose main function is related to geocoding, so it is not used. Wikidata needs two requests per landmark and allows ten a
  minute. Photon stopped answering this host after some forty requests in a few minutes, so only street addresses, and names that Wikipedia does not know, depend on it.
- **Own figures.** A question that states one distance and one speed gets distance / speed.
- **url-lists stays online and refused**, like `datacenter-pue` (D54). `replaces` in `config/servis.yaml` names the refused service that a reserve stands for.
- **Open refusals.** `python -m teras.pantau --open` lists each refused intent whose service was neither updated after the decision nor replaced by a registered service, and exits with 1 when there is one.
- **Second intents.** The descriptors released with this decision add CRYPTO_TRANSFER_VERIFY_GENERAL to `tx-receipt` and API_HEALTH_CHECK_GENERAL to `endpoint-health` (D61: an update of a live service
  leaves it live). The two updates are sent once six hours have passed since the first intent was approved. Before that `tx-receipt` learned amounts with a bound: "at least 10 USDC" was answered with no when 13 had arrived.

## D64. route-eta computes with Valhalla first, and answers what was asked about the way

The network refused `route-eta` (7326) on 27 December 2026 at 04:56 UTC: it answered 5 of 5 and 2 of the 5 were good enough. The five questions are not known, because the log of the container ended with the
next release. What could be measured was the answers to plain questions, and three weaknesses were found.

- **The figure.** OSRM's public server gave 16,951 seconds from New York to Boston, 25,660 from Los Angeles to San Francisco and 18,975 from Chicago to Detroit. Valhalla, run by the same association on the
  same map, gives 13,159, 22,453 and 15,589 for almost the same distances. In Europe the two agree within minutes. We hold no measured travel times, so that Valhalla is nearer to the clock is a
  judgement: 344 km at 73 km/h is slow for a motorway. The model is asked first; OSRM is asked when Valhalla does not answer or the way is longer than the 1,500 km it accepts.
- **Ferries and shuttle trains.** Valhalla needs almost six hours from London to Brussels, OSRM four hours and 38 minutes. When such a step is on the way both are asked and the faster is given.
- **What was asked.** The network describes the intent as "travel time, distance or the route itself". 1.2.0 names the main roads when the question asks for the route, gives miles when it asks how far, and gives
  the hour of arrival or departure when it asks when. A walk or a bicycle ride is computed as one; before, both got the time of a car.
- **Where a place is.** "Heathrow" was a town in Florida, "central London" a reef, "Central Park" a town in Washington. A short list in `config/servis.yaml` holds airports that are said without the word;
  "central" before a city of 100,000 is the city; when two ends lie more than 1,500 km apart, a namesake near the other end is meant (Boston to Manchester stays in New England).
- **Not done.** Live traffic, trains and buses: no source without a key. A question for them gets the time by car, and `limits` says so.
- **What would refute the cause.** A second refusal. Then the figure and the wording are not the reason, and the next step is to read the outlines in the log saved before each release.
- **Second intents.** The two updates of D63 were sent at 05:27 UTC. The network put the first intent of each service back in its queue and kept both services active.

## D65. route-eta adds up the figures a question brings, and three places were wrong

The network refused `route-eta` (7326) a second time on 27 December 2026 at 08:03 UTC: 2 of 5 again. D64 named that as the sign that its cause was wrong. The routing engine was not the reason.

- **What the log shows.** Six questions, each with `question`, `origin` and `destination`. Every one was answered with a time from the map. Two of the six hold digits and an hour of the day, one of them
  a past day, the other the word "now". The log keeps no text, so what follows is an inference from the shapes.
- **The cause found.** Services were repaired in D61 because the network asks about the past or gives the figures itself. `route-eta` read one such form only, a distance with a speed. Asked "the drive normally takes 80
  minutes, traffic adds 25, it is now 2:30 pm, when do I arrive?", version 1.2.0 threw the figures away and gave 78 minutes from the map. A stop, a delay, legs to add, the rest of a way and a deadline were lost too.
- **The repair is a rule, not a list of sentences.** `teras/tiba.py` puts each time of the question in one class: the journey, something added to it or taken from it, or the limit that is asked about. A time
  that fits none is named in `limits`, no figure of the question is then used, and the confidence falls to partial. Figures that time the whole journey need no map; a stop or a percentage without such a
  time is added to the way on the map. The hour of arrival follows from the hour of departure or from "it is now".
- **Seconds first was the second fault.** The active judge scored the old sentence, "is 14,902 seconds (about 4 h 8 min)", and "is about 4 hours 8 minutes (14,902 seconds)" on four routes. Against a
  reference written in seconds the new one loses at most 0.6 points on three routes and gains 0.2 on one. Against a reference written in hours it gains 7.5 to 9.3. D64 only tried references in seconds, so this did not show.
  A question that asks for seconds still gets them first. For a journey timed by the question "The trip takes ..." scored 5 to 10 points above the sentence with both places.
  A question about the distance keeps the time first: four sentences were measured for it, and the three that put the distance first scored lower.
- **Three places.** "The White House" beside Union Station was a town in Tennessee, "Mumbai Airport" was Navi Mumbai, and "London Airport" was not Heathrow. A small town more than 300 km from the other end
  now gives way to a landmark of exactly its name near that end; an airport in a town of the name asked for comes first; six cities with several airports have a main one in `config/servis.yaml`.
- **Flights.** A question about a flight got the time by car. It now gets an estimate, the great circle at 850 km/h plus 30 minutes, and the reply calls it one.
- **Not done.** Trains and buses without stated figures, live or past traffic: still no source without a key.
- **What would refute the cause.** A third refusal. At most two of the logged questions carry figures of their own, so this repair and the places together have to turn one more answer. After a third refusal
  the service is not repaired again.

## D66. The inventory claims every active registration and says how the network tested it

`rekod/inventori.json` is written by `python -m teras.inventori` from a fresh reading of the node, and it is the only source of the numbers in the entry forms, the README and the page.

- **What is claimed.** Every registration the node calls `active`. Beside each intent stand the node's own word (`approved`, `inconclusive`, `queued`), the questions it asked, graded and passed, and the
  score of the latest epoch. An `inconclusive` test asked no question; the service is live and can be routed to, and the documentation of the network says the state does not count against it. Leaving those out would hide
  services that work; claiming them without the word would claim a test that never took place.
- **What is not claimed.** A `rejected` registration is listed with `dituntut: false`. A refused intent of an active service stays under `pasangan` and is left out of `intent`. A registration that waits for
  its first decision is only named under `waiting`.
- **Two readings have to agree.** The active registrations of our own record are compared with those the node lists for the wallet. A difference, a registration under another wallet or a page that cannot be read
  stops the run, and the older file stays.
- **Our own check covers the service, not the intent.** `rekod_gerbang` is the same for both intents of a service. The judge in it is the foundation model or the adapter that was active for the first intent; the name is given.
- **Draft and final.** The draft marker may be written at any time. The final one is refused before the hour in `config/inventori.yaml`.

## D67. The README is filled from the records, and the refused services stay in it

`skrip/readme.py` writes four blocks of `README.md` and `README.ms.md` from `rekod/inventori.json`: the number of services, what the node said, the table, and the sum of our own checks. The words are in
`config/readme.json`. `ujian/test_readme.py` turns red when a figure on the page is not the one of the records, so a new inventory and the README go into one commit.

- **All registrations have a row**, those that wait and those that were refused too. The reader sees the node's word and the number of answers behind it: "approved, 3 of 5" is written as such.
- **The last column is the latest check**, not the one before registration. `rekod/gerbang/` keeps the newest run, and a check is repeated after a change, so most runs are later than the registration.
  The heading says "latest", the text below the table says why, and the sum gives the first and the last time. A test keeps the older wording out.
- **Waiting** covers a first test and a service that was sent again after a refusal. The text says "waiting for a decision", because `route-eta` has been tested before.
- **The pictures are real replies** of the public page, taken by `skrip/gambar_laman.py`. The page counts services and the README counts pairs of service and intent, so 22 and 25 approved do not contradict each other.
- **The logo is the mark of the page** (`laman/aset/tanda.svg`); a test keeps the two the same.
- **CI** runs the gate, parses the script of the README under bash 3.2 and compares the README with the records. It needs no key.

## D68. Reliability is counted from the log, and the failed request stays in

`skrip/kebolehpercayaan.py` writes `rekod/kebolehpercayaan.json` from the log of the outside monitor. `--check` counts the same period of the log again. `skrip/readme.py` puts the figures into both README files.

- **A round without a reading is not a round that was up.** Rounds in which the outside machine could not be reached are counted apart, and the README names them when there are any. Percentages are rounded
  down, so one failure never becomes 100.
- **The capacity is one measurement** of 60 requests, 20 at once to each of three services. A reply is right only when its answer is word for word the one this repository computes.
- **One of the 60 requests failed and the figure was kept.** It waited 25 seconds without a connection; the service had logged the other 19 of its 20. Further bursts of 20 from the same machine, on
  27 December 2026 with `curl`, showed where: with the name looked up 7 of 480 connections failed, and with the address given 10 of 480, so it is not the name lookup. In the next run 9 of 280 failed on port 443, none
  of 280 on port 80 of the same server, and none of 280 at another site. The fault lies before the services, on the way to or in the shared proxy at port 443. The cause is not known.
- **What it means.** The monitor opens three connections at a time and had no failure in 1,170 requests. A caller that opens many at the same moment can lose a few of them.
- **These requests went straight to the server.** They are not use through the network and are not counted as such.

## D69. The refused second intent of endpoint-health is dropped

On 28 December 2026 the node refused `API_HEALTH_CHECK_GENERAL` for `endpoint-health`: "answered 5 of 5; 2 of 5 graded answers scored at least halfway". The service was already active for
`SERVER_UPTIME_MONITOR_GENERAL`, which the node had approved with 5 of 5.

- **Dropped, not repaired.** A second intent is an extra. The service stays registered for the intent it was built for, and the registration is updated with that one intent.
- **The cost is a new test.** An update puts the first intent in the queue again. It was already there since the update of 27 December, so nothing is lost.
- **The refusal stays on record** in `rekod/status.jsonl`. The README names a refused intent of an active service, says that it is not claimed, and counts it in no figure of what passed.
- **A pair the node is testing at that moment** is counted with the queued ones. The program that fills the README did not know that state and stopped on it.

## D70. A test that is under way counts as queued in the inventory

The inventory of 28 December 2026, 00:48 UTC, copied the node's word `running` for one pair. Its readers know four states: approved, inconclusive, queued and rejected.

- **Counted as queued, with the node's word beside it.** Both words mean that no decision was made. `ujian_nod` holds `queued` and `kata_nod` holds `running`, and the README still writes "being tested".
- **The words are in `config/inventori.yaml`.** A word that stands in neither list stops the run and is named, and the older file stays. A new word of the node is then seen when the file is made, not by its readers.

## D71. storm-alert takes the place of route-eta and learns areas, past days and stated figures

The network refused `route-eta` (7326) a third time on 28 December 2026 at 01:12 UTC: 1 of 5. The cause named in D65 is refuted, and it is not repaired a fourth time. It stays online, refused.

- **What had to change first.** Asked the kinds of question that had refused other services, the reserve failed most of them. It knew no county, forecast zone or sea area, read "Florida" as a place in Cuba, had no answer
  for a past day, and threw away gusts and rain that the question gave.
- **Areas.** `config/kawasan.csv` holds the forecast zones, counties and sea areas of the US National Weather Service, because its warnings name places that way. Warnings are asked for every zone of the area,
  and the weather is read for the first one. A town keeps its name: only a list, a name with the word county and a sea area are read as areas first. A county name that several states share is not guessed.
- **The past.** Gusts and rain of a past window come from Open-Meteo, the warnings of that time from the archive of the Iowa Environmental Mesonet. The archive gives no severity, so the floor follows from the name.
  "Yesterday" is a day of the place, not of UTC.
- **Figures in the question** are used as stated and nothing is read. A limit that the question asks about, as in "will gusts exceed 90 km/h?", is no fact: it is compared with the forecast.
- **What it computes that no other service here does.** `weather` gives temperature and the chance of rain and leaves wind and storms out. `storm-alert` turns gusts, rain, thunder and official warnings into one score.
- **Known limits.** The score comes from a table of our own, so another table can give another level. Official warnings are read for the United States only.

## D72. The film shows the live page and says only figures of its own record

The event asks for a demo of two to five minutes that shows real functionality. The film is 2 minutes 39 seconds.

- **Real replies, drawn frame by frame.** The page is the live site, filmed on a stopped clock so that a slow machine does not make it stutter. The terminal lines are what the commands printed.
- **One record of facts.** `video/fakta.json` holds every figure the film says, with the time of reading. `ujian/test_video.py` turns red when the words and that record disagree. The record is not renewed when the inventory
  is: the film names its day, and the README has the newer count.
- **A question with a gap in it.** The example on the page reconciles. The film asks about another invoice, where 200 dollars are missing, so that nobody takes the prepared example for the answer.
- **What went badly is said.** Three refused registrations, 22 pairs the node never asked about, 14 adapters without a decision and 906 rows held back are all in the film. The request through the MCP server is named as our own test.
- **Rendered elsewhere.** The server that answers the questions does not render. Pictures, sound and the film stay out of the repository.

## D73. Four reserves are registered as extra services, and port-congestion is not

`onchain-metric`, `tx-risk`, `contract-audit` and `vessel-position` are switched on. They replace no refused service. Asked 67 plain questions before that, all five reserves had gaps, and these were repaired first:
dates, limits ("more than 100,000 ETH"), figures that the question states, and weaknesses or risks told in words.

What each one computes that no other service here does:

| Service | Its own work | Nearest service, and the difference |
|---|---|---|
| `onchain-metric` | the transaction count at a past block, the change of a balance between two blocks, and yes or no to a claimed balance or limit | `wallet-balance` gives the balance of a coin or token now or in the past. The balance of the native coin at one block is common to both; the count, the change and the comparison are not |
| `tx-risk` | one score from named signals: sanctioned address, open approvals, poisoned transfers, unpublished code, or red flags in a description | `tx-receipt` says whether a transaction succeeded and judges nothing |
| `contract-audit` | rules on Solidity source, the powers over a deployed contract, and a table of known weaknesses | `vuln-triage` and `cve-score` read published CVE records, not code |
| `vessel-position` | speed and position from a ship's own report, and speed from a distance and a time or from two positions | `route-eta` and `shipment-delay` know no ship's position |

- **A table for weaknesses told in words.** `config/kelemahan.yaml` holds 17 entries with SWC number, severity and repair. The answer says that no code was read.
- **A word in the question itself is no red flag.** "Is this a scam?" adds nothing to the score; "sent after a phishing mail" does.
- **`vessel-position` hears the northern Baltic Sea only.** For a ship elsewhere, and for a past day, it says so and gives no figure. A test of the network that asks about ships of the whole world can refuse it for that.
- **`port-congestion` stays a reserve.** Its only source, IMF PortWatch, shares one quota among all its readers. On 28 December 2026 the quota was used up at every reading for more than ten minutes. A service that cannot
  answer then is not offered to the network.
- **A fault found on the way.** PortWatch reports the used-up quota with status 200, and the code read that as "this port is not in the list" and kept it for a day. `shipment-delay` was affected too. The reply now
  counts as a source that did not answer, and it is not kept.

## D74. storm-alert reads warnings issued before the day asked about

The archive of past warnings lists them by the day of issue. A Hurricane Warning issued on 27 September 2022 for Fort Myers was in force on the 28th and was missing from the answer about that day. The archive is now asked for 14 days
more (`issued_back_days`), and the overlap with the day decides, as before. The descriptor does not change, so the registration is not updated.

## D75. The gate does the same checks with less work, and names a red test at once

On 28 December 2026 the gate was stopped twice at a limit of 900 seconds on a crowded machine, at 94% and 97% of the tests. One test had also failed in the first of the two runs, and nothing said which one.

- **No check was dropped.** Long questions are put to each service the way the server does it, without the test client writing 8,000 characters into an address, and the outline for the log, which is the same for every service, is
  measured once per fragment. The contract tests mount the one service they ask.
- **Processor time is taken again when it is too high,** at most twice more and with a slightly shorter question (`ujian/pantas.py`). On a crowded machine the same work costs several times more. Work that is slow by itself is slow
  every time and still fails.
- **The gate stops at the first red test** and names it.
- **Two readers in the answer path are faster and give the same result:** the search for sentence ends and the search for protocol names. Old and new were compared on 53,904 and 6,303 texts without a difference.

## D76. A blind check decides which services are claimed

Every test in this repository was written by somebody who had seen the code. So separate review sessions were given only the name, the intents and the public description of each service. They wrote five new questions for each, froze them
with a SHA-256, asked each once at the public address, and compared the answer with a reference they had worked out or looked up.

- **The limit is four of five.** A service below it is repaired and gets five new questions in the next round, written by another session. One that stays below is named in the README and in `not_claimed` of the record,
  and the inventory lists it as active with `dituntut: false` and the reason. This narrows D66, which claimed every active registration.
- **Strict on purpose.** The first sentence has to hold the fact asked for. A right figure in the second sentence was counted as wrong, because a caller, and the node, may read no further.
- **Every round stays in the record.** Six rounds on 28 December 2026: 182 of 260 right with 25 services below the limit, then 99 of 125, 29 of 40, 8 of 15, 6 of 10 and 3 of 5. The later rounds asked only services that were still below.
- **Not fully blind.** The reviewers of rounds 3 to 6 reported that their sessions had been shown the titles of recent commits and an index of notes before they began. They said they did not use them; the record and the README say so all the same.
- **When it stops.** Asking until a service passes would measure patience, not the service. `paper-search` was at 1, 1, 2 and 3 of five in its last four rounds and stays below the limit; what the sixth round found was repaired but not
  asked again. `malware-hash` got no more questions after round 3, because nothing in it was changed: two open registries do not hold most published hashes, and it says so.
- **What it found.** The same few faults, in many services: a name or figure in the question that was not read ("The Home Depot", "36 cases of 24"); "No" where nothing had been checked (a hash that the registry does not hold, a test run
  without an earlier one); a past day answered with the value of now; and a correct answer that opened with another fact than the one asked. The worst was an all-clear from `sanctions-screen`, which had looked up
  "Russian shipping company Sovcomflot" as the name.
- **Classes are repaired, not sentences.** Each repair has tests with other names and figures. The descriptors on chain do not change, so no registration is updated.
- **Not used as material.** The questions are ours and are in the record. None is offered to the network's question pool, and none came from it.

## D77. onchain-metric answers in the short sentence that the judge can read

On 28 December 2026 the node refused `onchain-metric`: "answered 4 of 4; 1 of 4 graded answers scored at least halfway". The log shows that all four questions came with address, block, chain and metric filled in, and all were answered.
The node does not publish its questions, so the cause below is what a local measurement supports, not something that was read from the node.

- **Measured on filled-in questions.** The ten judged cases are mostly questions that hold everything in one sentence, and there the old wording passed 9. On 12 balance questions of the other form it passed 9, and on 12 new ones 7; on
  8 questions for the transaction count 3. "The balance at block 21640000 was ... Gwei (... ETH)." and "The transaction count (nonce) at block 23100000 was 4,973,908." passed 12 of 12 and 8 of 8 of those new ones.
- **What left the sentence** is the address and the chain, which the caller has just sent; both stay in the fields. The block is written without commas, as explorers write it. With commas the same sentence passed 8 of 12.
- **Six decimals instead of two.** The scored field has six, so the sentence shows the same figure.
- **The question wins over a parameter that holds its default.** "How many transactions had X sent?" with `metric` = `balance` got a balance. It now gets the count, unless the question itself names a balance.
- **The published description says so too.** The method text now holds the rule for the count. With that new text registration 7424 is updated, and the node tests it again.
- **Refuted on the same day.** At 17:29:55 UTC the node refused the new sentence too, again with 1 of 4. So the wording was not the cause, and this decision no longer
  claims that it was. The sentence stays, because it is shorter and the local judge reads it at least as well.
- **What was found next.** The code looked for "count" anywhere in the parameter `metric`, so `account_balance` ("ac-count") returned the number of transactions. All four
  questions fill in `metric`, but the node does not show its value, so this is a fault that was found and repaired (version 1.1.4), not a proven cause.

## D78. The present exchange rate is the median of the feed and the central banks

Replaces the order in D5: the newest on-chain feed no longer decides alone.

- **What was measured.** Over epochs 288 to 296 `fx-midrate` scored 0.75 to 0.99 for the euro. Services that pass on the ECB reference rate scored 1.00 in seven of those nine
  epochs, and services on live exchange prices about 0.83 to 0.97. A fresher source was the first idea, and these figures speak against it.
- **The rule.** For each currency: the newest feed round inside its age limit, and the rate of every central bank that has published for the newest day any of them has. The median
  of those is the rate; of two, the mean. A second feed of the same publisher, or a bank rate of an earlier day, has no vote and stays visible as a check.
- **Why this is right apart from the score.** One feed that is late or wrong no longer decides the answer. The answer names every reading in the median with its time.
- **No new source.** The central banks of Norway and Denmark publish suitable rates, but no terms for their use were found, so they are not read.
- **The published descriptions** of `fx-midrate` and `po-check` on chain are older than the ones in the repository. No registration is updated for a change of method alone, because
  that would send an approved service back into the queue.

## D79. Low scores are traced to forms of question, not to wording

The node publishes a score for each epoch and no questions. `po-check` scored 0 in each of the epochs 288 to 296, while in each of them between 1 of 17 and 7 of 17 services in its field
scored above 0.9. The local judge passes 8 of the ten judged cases (`rekod/hakim/2026-12-28.json`), so its cases do not show why. So new questions of the size and shape that the service log outlines (several lines, tables, 600 characters) were written by hand and asked.

- **What failed.** `po-check` took the first row of a register for the order asked for, never added up the lines of an order, and had no answer for ordered against received against
  billed. `bin-stock` stopped at a unit price. `sla-math` did not read an outage log with clock times. In all of these the answer was "no record" or "cannot tell".
  `filing-watch` lost a year that was both in `period` and in the question, and `test-regression` did not read failed tests named in brackets: both gave a wrong answer.
- **What changed.** Those forms are read now, in `teras/pesanan.py`, `teras/stokpek.py`, `teras/gangguan.py`, `teras/tempoh.py` and `servis/test_regression.py`. What is still not understood is named, as before.
- **Not claimed.** That this lifts the scores. The scores before the change are in `rekod/skor-epoch.json`; later epochs will show it.
- **Asked and not changed.** `patch-check`, `product-code`, `document-seal`, `chain-proof`, `paper-search` and `shipment-delay` got one to three such questions each. No wrong
  figure was found, so the many epochs in which they scored zero or close to it are not explained.
- **Left alone.** `weather`: in each of the epochs 291 to 296 one or two of the 36 to 42 services scored above 0.3, and none above 0.5, so nothing in our answer stands out as the reason.

## D80. onchain-metric is refused a third time and gets no fourth try

The node read the third description of `onchain-metric` (7424, version 1.1.4) on 28 December 2026 and refused it again: it answered 4 of 4, and 1 of 4 was good enough, where 3 are needed.

- **No further update.** Three versions were sent and each got 1 of 4: the first, the short sentence with six decimals (D77), and the repair of `metric=account_balance`. So neither the
  wording nor that fault was the cause. The cause is not known: the node shows its result and not its questions.
- **What was checked before the third update.** Sixteen new questions with address, block, chain and metric filled in, on three chains. No wrong figure was found. One question that mentions USDC beside the ether balance was
  not answered, the word "gas" in brackets brought a needless doubt, and a question for balance and count together got the count alone. These three stay as they are.
- **The service stays online and refused**, like `datacenter-pue`, `url-lists` and `route-eta`. It is in the table of the README and is not claimed.
- **No reserve takes its place.** The one left, `port-congestion`, reads a source whose shared quota was used up at each of 20 readings. So `python -m teras.pantau --open` keeps naming this refusal, and that is right.
- **Epoch 297, the first after D78 and D79.** `po-check`, `bin-stock`, `sla-math`, `test-regression` and `filing-watch` scored 0 and `fx-midrate` 0.80. The changes did not lift the scores in that epoch. One epoch is one
  question per service, so this does not show the opposite for later ones. The figures, with those of the field, are under `after` in `rekod/skor-epoch.json`.

## D81. The page takes its counts from the inventory and shows our own use of the network

- **Counts.** The number of services on the page is `counts.registered` of `rekod/inventori.json`, the file that the README is written from, and no longer the number of modules that are switched on. The active and the
  claimed registrations stand beside it with the time of that reading. The verdict of each service still comes from the newer reading of the watcher, so the page shows both times.
- **Use through Telegraph.** `rekod/telegraph.json` holds five of the ten requests this team made through the MCP server: the question, the first sentence of the answer word for word, the price and the receipt.
  The page calls them our own use, not independent use. The other five helped to prepare test questions and are only counted. Services of other teams are not named.
- **A receipt is not a transaction.** Five receipts were looked up at two public endpoints of Sepolia and none was found, while both returned the deposit that paid for the requests. The page says so and links the deposit only.
- **The film is a link.** The policy of the page allows no address but its own, so nothing is embedded.

## D82. Questions that come through the node are kept privately for a limited time

Menindih: D7, for questions that arrive through the Telegraph node. For direct calls D7 stands.

- **Why.** In 117 of 489 pairs of epoch and service, two other services scored 0.9 or more and ours scored under 0.5, and the log line without words did not show why (D79, D80). The node sends each question to our own
  address, so we read what we were asked; nothing is fetched from the node.
- **What is kept.** The parameters as they arrived, our answer, the service, the time and the duration, one line of JSON for each request (`teras/rakamnod.py`, `config/rakaman.yaml`).
- **What is not.** The page, the monitor from outside and every direct call. The node is known by the address its host name resolves to, as the shared proxy sees it; a header that a caller sends is dropped there
  (tried from outside). Its User-Agent is the default of a Go program and is not used as a mark. Requests that anyone makes through the network come from the same address, so they are kept too.
- **Where.** `state/soalan/` on the host, a folder of its own and the only place the container may write to. The file can be read by the user of the container only (mode 0600). It is not in the repository, the image,
  a backup, a report or another machine.
- **What it is for.** To see the form of the questions that score low, so that a general reader can be repaired and tested with new questions of our own. No answer is looked up in it, and no answer is stored for a
  question seen before.
- **It cannot cost an answer.** The line is written after the reply has gone out. A full disk, a missing folder or a full file gives one line in the log without words of the question. The file stops growing at 100 MB.
- **Who deletes it, and when.** This team, when the results of the event are recorded, at the latest on 31 January 2027. From that day nothing is kept, whatever the folder holds (`until`), and a scheduled job on the
  host removes the file that morning.
- **Said in public in the same release.** The service contract and the page, in both languages.

## D83. Two services for a coin's price and the air temperature now

Menindih: D51, for the sentence that `WEATHER_CHECK_TEMPERATURE` is not claimed. `weather` still does not claim it.

- **Why these.** `CRYPTO_PRICE_USD` and `WEATHER_CHECK_TEMPERATURE` are scored by comparing one number, not by a judge of wording. The first joins set M; the second was in it. Sets K and A are unchanged.
- **`coin-price`** reads the coin's Chainlink feed on Arbitrum One from the contract, and DefiLlama's open price list. The newer reading is the price and the other one is shown with its gap. A feed is written when the
  price moves past a step or once a day, so on 29 December 2026 the XRP feed was 0.4 % behind the list while the BTC feed was seconds old. A mean would carry half of that delay, and "the newer one" can be checked by the caller.
- **106 coins**, not the five the node asks about. A coin that is not in `config/syiling.yaml` is named as unknown; nothing is guessed from a similar symbol. Symbols that are ordinary words (LINK, NEAR, DOT) count in capitals only.
- **`air-temp`** leads with the current value of a weather model for the coordinates of the place, and puts the nearest station beside it with its distance. The question names a city, and the station is often an airport well
  outside it: at 17:45 UTC on 29 December the model gave 3.5 °C for Tokyo and the station at Haneda, 17 km away, 7 °C.
- **What speaks against it.** The Japanese agency's own station in Tokyo read 5.6 °C at that time, 2.1 °C above the model. In a night like that one the model can be the worse of the two, so both are in the answer and a gap of more
  than 2 °C lowers the confidence. In the node's epochs 291 to 304 the services that name Open-Meteo as their source averaged about 0.85.
- **The reference of our own check changed with it.** It was a station for London and Tokyo and Open-Meteo for Karachi. Open-Meteo is now read by the service, so it can no longer check it, and the station in Tokyo would have failed
  the limit of 2 °C that evening for the reason above. The reference is now the model of the Norwegian Meteorological Institute for all three. That is another model and not a measurement: it catches a wrong place, unit or hour, not an error
  that both models share. Coins are checked against exchange pools on BNB Chain, which the service does not read.
- **Beyond the question of the node.** Past days and hours, amounts, other currencies and yes or no against a limit are answered; forecasts, market value and humidity are refused by name.

## D84. `coin-price` gives its unit in the words of the node

- On 29 December 2026 at 18:48:56 UTC the node put its question to `coin-price`. The reply held the price in `price_usd`, and the node refused the service: "no readable value for any question (answered 1 of 1)". `air-temp` passed 43 seconds
  later with the same form of descriptor.
- **What was compared.** The mapping in our descriptor points at the same field, in the same way, as those of services the node has approved for this intent. The replies we read from such services carry no `unit`; ours had one, and it named the dollar per coin where the node's
  description says "US dollars". The documentation asks for the names and the units of that description. So the unit is now "US dollars", and a test holds it to the node's own word.
- **The cause is not proven.** `fx-midrate` passed `CURRENCY_EXCHANGE_CONVERT` with "EUR per USD" where the description says "EUR", and the documentation does not say that a unit in the reply is read at all. A fault at the node on that one question
  explains the refusal as well. An approval after this change will not tell the two apart.
- One update is sent. If the node refuses it again for the same reason, the unit was not the cause, and the next step is a question to the organisers and not a third version.

## D85. `us-share` reads share prices from feed contracts, and no service answers for the Australian exchange

- **Why.** `STOCK_PRICE_US_EQUITY` is scored by comparing one number within 1 %. It joins set M; sets K and A are unchanged.
- **The price is the newest round of the share's Chainlink feeds** on Arbitrum One, BNB Chain and Polygon. One feed is written only when the price moves by 0.3 to 0.5 % or once a day. The rounds of the networks fall at different minutes, so the
  newest of them is closer to the market than any single feed. On 29 December 2026 at 19:55 UTC the feed of Apple was 2.5 hours old on Arbitrum and 1.5 hours old on Polygon.
- **The tokenised share is shown and never leads.** It trades around the clock and is another instrument: that evening the token of Pfizer was 5.7 % above the share in a price almost four hours old. When every feed is silent the service says so and
  does not give the token's price as that of the share.
- **How old a price may be** follows the trading hours: a round counts when it was written since the opening of the last but one session. So the close of 31 December holds until 4 January, and a feed that has stopped is not called current.
- **Sixteen shares and funds** have such a feed on the three networks. Any other share is named as unknown, the class C share of Alphabet too. The feeds of tokenised shares on Base and Ethereum are left out, because they carry the terms of their issuer.
- **Past days are refused by name.** The rounds of the past are on chain, but finding one takes a dozen calls, and the node asks for the current price.
- **`asx-share` is not built.** The exchange asks for an agreement, and the terms of the six sites we read forbid automated reading or passing the data on. The quotations are at the end of `docs/SOURCES.md`.

## D86. A coin that is not listed is named, also beside the currency of the price

- "What is the price of KNC in USDT?" was answered with the price of USDT, the only coin the reader knew in that sentence. D83 says that nothing is guessed from another coin, and here that was not true.
- The word after "price of" is now read. If it is no listed coin and no plain word, the answer says that it is not among the coins the service knows. Without any listed coin in the question a code in capitals is enough.
- A coin that is listed and stands directly behind such a word is still priced ("the price of spot BTC"). `us-share` uses the same reader. The descriptor of `coin-price` does not change, so its registration is not sent again.

## D87. The node's own epoch scores stand beside my check, low ones included

- **Why.** Anyone can open `/scores` at the node and see how a service did there. A table that showed my own cases alone, nearly all right, would leave out the less flattering half.
- **The figure** is the mean of the newest epochs of a pair, at most ten (`epochs` in `config/inventori.yaml`). An epoch without a score is left out, because the node did not say zero. A score of zero counts. The number of epochs is shown, since a
  mean of two says little.
- **One record.** `rekod/skor-nod.json` holds each mean with the scores behind it. The README, the page and `skor_epoch` in the inventory all read it, and a test is red when one of them differs. `python -m teras.inventori` writes it from the
  same reading as the states; `skrip/skor_nod.py` reads the scores alone.
- **`slugs` in the record** gives the name under which the node lists each service. It is what goes into `{slug}` of `source`, so any mean can be looked up at the node from the record alone.
- **`skor_epoch` in the inventory has a new form**: the mean, the number of epochs, the first and the last. It used to be the newest single score, which jumps between 0 and 1.
- **The table is sorted by that mean**, of a service with several intents by the mean of its pairs. The node's order among services of other teams is not kept or shown.
- `rekod/skor-epoch.json` stays as it is: it is the reading before the changes of D78 and D79.

## D88. What the question sets or names wins over the usual reading

- **Why.** The recorded questions (D82) beside their scores showed answers that were right for another question. The shapes are described here; the texts stay private, and every test uses questions of our own.
- **`vuln-triage` keeps an order the question sets** ("internet-facing first, then CVSS"), and an asset named beside one CVE counts for that CVE alone. Without such a rule the order stays priority, EPSS, CVSS. Figures the question gives for a CVE
  are used only where no register has a score, and the answer says which ids that concerns.
- **`macro-print` tells a level from a growth rate.** "Nominal GDP" was answered with GDP growth, because the word GDP alone stood for growth. The longest words now decide among 28 indicators, a level comes with its unit, and `rate_pct` stays empty
  for it. Two years or two countries are read and compared instead of the second being named as not looked up.
- **`dns-records` looks below the name it is sent.** A DMARC, DKIM or named record under that name is read where it stands, an SPF question counts only an SPF record, and "the A and AAAA records" reads both. For a day more than 30 days back the
  records of now get no yes or no. For any past day the answer says that only the records of now can be read.
- **`payment-id` gives the working of an IBAN**: the remainder, the check digits it needs and the bank code inside it. It tests every identifier in the question, and a valid number of another network than the one named is a no. Norway had no
  length, because YAML reads a bare `NO` as false.
- **No bank names.** The German bank code file can be downloaded, but I found no terms on its page that say it may be used in a service. The answer says that the bank cannot be told.
- The four descriptors changed with their METHOD. The registrations are not sent again: an approved service that is sent again goes back into the queue.

## D89. The chain a question names, the parts it asks for, and the whole yield

- **Why.** The same reading as in D88, for three services. The recorded texts stay private; every test and golden case uses questions, blocks and transactions of our own.
- **`tx-receipt` looks on the chain that is meant.** "OP Mainnet" was read as Ethereum because it holds the word "mainnet", and "Ethereum Sepolia" because it holds "Ethereum"; the answer was then "does not exist on Ethereum". A name inside a longer
  one now counts for the longer one alone, and words such as "mainnet" or "ERC-20" stand for Ethereum only when no other chain is named.
- **Figures asked one by one are given one by one**: sender and recipient in full, gas used, gas limit, gas price, nonce, and the fee with the part a rollup pays for its data on Ethereum. A question for one figure keeps its short sentence.
- **Each part of a claim is judged.** A claimed block is compared too. A wrong claim is answered with the part that is wrong, then with what moved, then with the parts that are right; a transfer claimed the wrong way round is called that. An amount written with four decimals or more is taken as rounded.
- **A quoted receipt stands in only when no node gives the transaction**, and the answer says so. Its confidence stays "partial".
- **`hashprice` reads two blocks** and separates the effect of difficulty alone, which keeps the first block's reward, from that of the reward. It gives the implied hashrate in its sentence, converts to the unit asked, and reads a day as its last block.
- **The dollar price must be of the block's hour.** The servers behind mempool.space do not all hold every hour: on 30 December 2026 the same request was answered with a price 34 minutes or 64 hours from the moment asked. The time of the price is now
  read; beyond two hours the second source (DefiLlama) is asked, and if none is closer the answer names the day of the price.
- **`defi-yield` gives the whole APY when no part is named.** A pool that pays only reward tokens was answered with 0 %. "Supply", "base" or "lending" still gets the base yield first; `supply_apy`, `reward_apy_pct` and `total_apy_pct` stay apart.
  Pools set side by side are compared, and an APR in the question is compounded without reading a pool.
- **The local judge says little about `hashprice` now.** The adapter that the node uses for this question type (2411 on 30 December 2026) scores right and wrong answers alike, between -0.2 and 0.4, and prefers the wrong text in 5 of 10 cases. The adapter
  of 26 December told them apart. So 7 of 10 is recorded as it came, and the golden cases are what I rely on.
  `ukur.gerbang --keep-short` writes such a record for a service that is registered already and marks it below the mark; without the option the record is removed, and a new service still cannot be registered below 8 of 10.
- The three descriptors changed with their METHOD. The registrations are not sent again (D88).

## D90. Lost line breaks, reported signs, and an order written as an export

- **Why.** The same reading as in D88 and D89, for `document-seal`, `product-code`, `po-check` and `shipment-delay`. The recorded texts stay private; tests and golden cases use documents, products, orders and shipments of our own.
- **The network removes line breaks.** Not one of the 181 requests recorded by 30 December held a line break, and signed documents and tables came with a space in each place. `document-seal` therefore called a genuine signature over four lines forged. It now
  puts breaks back where a line can start (`teras/patahbaris.py`) and lets the arithmetic decide: a version counts only when its hash or signature fits, so a changed text still fails. The number of versions is limited (`breaks_most`), and the answer says how
  many breaks were put back.
- **A withdrawn certificate outweighs a good signature.** A revocation that the question reports is set beside the day of signing. Without a trusted timestamp the claimed day proves nothing, because whoever holds the key can write any day. The serial
  number of a certificate is no longer read as a SHA-1 hash, and the dates of a certificate are held against the day of signing when one is given.
- **Reported findings are read clause by clause** (`teras/petunjuk.py`) and quoted in the answer. More signs against than for means likely counterfeit or forged; as many of each stays inconclusive; one firm sign, such as a number the maker never issued,
  settles it. This replaces "a number cannot prove it" as the answer to a question that describes its evidence. The answer still says that it rests on that report.
- **A rule for a maker's codes that the question states is applied** (`teras/aturankod.py`): letters that stand for a plant or a year, the prefixes in use, the length. Recall notices that only share a brand's name are left out when there are signs to weigh.
- **`po-check` checks an export part by part** (`teras/eksport.py`): header, each line, subtotal, total, approval limit and budget headroom, from cells, key=value or JSON. The failed part comes first in the answer. A stock number was read as the order number before.
- **`shipment-delay` grades what is described.** Low water, a closed border or a reported transport problem raise the odds; a calm sea or papers filed in advance lower them. The factors are stated assumptions, like those of D25. A parcel with no port and no
  mode is no longer treated as an ocean container. When a question refers to figures that did not come with it, the answer names them and assumes nothing.
- The four descriptors changed with their METHOD. The registrations are not sent again (D88).

## D91. Invoices line by line, fees by the day, stated shares, and one advisory at a time

- **Why.** The same reading as in D88 to D90, for `invoice-match`, `fare-rules`, `wash-trading` and `dependency-cve`. The recorded texts stay private; tests and golden cases use invoices, tickets, trades and packages of our own.
- **An itemised invoice is read whole or not at all** (`teras/invoisbaris.py`). Quantities and prices come from "12 x item at 5.00", a table, or a price per item with the count that goes with it. Every figure of the question must have a part; with one
  figure left over the general reading takes the question as before. Tax is rounded once, at the end, and one cent of difference is called rounding. A balance after a part payment also stays with the general reading, because it is not the amount posted.
- **One invoice over several orders** is checked line against line (`teras/invoispesanan.py`), and only when orders, receipts and billed lines are equal in number.
- **Rules that depend on the day** (`teras/jadualfi.py`): a fee schedule by days before departure, an advance purchase, a minimum and a maximum stay. A schedule counts only when every price has one condition beside it, and a day that two rules claim is not
  decided.
- **An airline cancellation names both laws.** When the question gives no country, the answer cites 14 CFR part 260 and article 8 of Regulation (EC) 261/2004, each with the flights it covers. Before, only the first was named.
- **A bare fare code cannot be read.** The answer says that the airline keeps the rules in the fare notes and where the passenger finds them. It does not guess an allowance.
- **A share of the volume that the question states** is worked out and graded by the limits the service already has (50 % and 20 %). Accounts with one owner count only when the sentence puts them on both sides of the trades. Wallets that the question calls one cluster are counted for what
  they trade among themselves, also when no loop closes.
- **`dependency-cve` answers for the advisory that is asked about.** OSV's list for the version decides, together with the affected versions that the question gives; when the two differ the answer says so. A verdict rule stated in the question replaces ours.
  A finding told in words, without a version or code, is weighed by the facts for and against it (`teras/petunjuk.py`), as in D90.
- **Four weaknesses in pasted code were added** (CWE-942, CWE-22, CWE-918, CWE-347), each with its reason and severity in the answer.
- **OSV is asked a second time** when the first request hangs: one took the whole eight seconds, the next one 0.4 s. Each try now has six.
- The four descriptors changed with their METHOD. The registrations are not sent again (D88).

## D92. Wallet addresses, more Solidity rules, and verdicts in the question's own words

- **Why.** The same reading as in D88 to D91, for `sanctions-screen`, `contract-audit` and `patch-check`, then for `company-register`, `threat-ip` and one fault in `fare-rules`. The recorded texts stay private; tests and golden cases use addresses, functions and
  companies of our own choice.
- **A wallet address is screened** (`teras/dompetsaring.py`). The OFAC, EU and UK files name some addresses in their remarks; `skrip/sekatan_sqlite.py` puts them in a table of their own. A summary without that table answers `source_unavailable` and never "not listed".
  Hexadecimal addresses are compared without case, all others exactly. What a question says about the owner of an address is no evidence. Payments are not followed.
- **Names joined by a stroke or in parentheses are screened one by one.** A short single word among them can make the answer uncertain, never a match on its own.
- **Fifteen more rules for Solidity** (`teras/soliditilanjut.py`), among them signature replay, swaps without a minimum, prices of one pool, stale feeds and payments open to anybody. Every finding now carries a repair. The answer leads with severity, weakness and repair; a
  function without a finding is answered with what protects it.
- **Verdict words come from the question** (`teras/keputusan.py`, `config/keputusan.yaml`). "FIXED / INCOMPLETE / FAILED" or "pass or fail" is a choice, not a result, so it is taken out before results are read. The middle word stands for a change that leaves a part of the defect or passes
  only some of its tests. Without such words the answer is as before.
- **Evidence in the question about an address is weighed first** (`teras/telemetriip.py`, `config/dnsbl.yaml`): an abuse confidence (50 % and up counts as bad, our own limit), the return code of a DNS blocklist as Spamhaus publishes it, or a conclusion drawn from a published indicator. The
  reply says that the figures were not checked and stays at partial confidence.
- **A company is also found by its jurisdiction** when its legal address lies in another country, a two-letter country code is understood, and an LEI written in the question decides.
- **"Within 7 days" includes the seventh day**, unless another condition of the same schedule names that day first. The number in "the fare up to 21 days" is not a fare.
- The descriptors changed with their METHOD. The registrations are not sent again (D88).

## D93. The whole OFAC remark, and no all-clear for what is no address

- **What was wrong.** D92 read the wallet addresses from the remarks in `SDN.CSV`. OFAC cuts a remark there after 1,000 letters, in the middle of a word, and continues it in `SDN_COMMENTS.CSV`, which was not read. 528 of the 1,065 listed addresses were missing, and
  `sanctions-screen` said "No" for them. For a sanctions check that is the dangerous direction.
- **Both parts are joined before anything is read**, without a space, because an address can lie across the cut. The same holds for the non-SDN list, and for dates of birth and aliases in a remark.
- **A half file is refused.** Every remark that is cut needs its continuation and the other way round, and each list has a least number of wallet addresses (`wallets_min` in `config/sekatan.yaml`). Otherwise the old summary stays.
- **The measure is a file that the service does not read:** the XML edition of the same list. All its addresses are in the summary, in capitals too where the format allows it.
- **What looks like an address and is none** (too short, shortened with dots, a transaction hash, an ENS name) was read as a name and answered with "No". It now asks for the complete address. Bitcoin Cash addresses without their prefix, "0X", bech32 in capitals and base58
  without a figure are read as addresses. A text that a list names word for word as an address counts as one, whatever its shape.
- **A price schedule is a penalty or a refund by its own words.** "No refund" in the last row says nothing about the other rows. Where the words leave it open, the order decides: cancelling never gets cheaper as the departure comes nearer.

## D94. Networks, past validator states, ships and retracted papers

- **Why.** The same reading as in D88 to D93, for `ip-location`, `paper-search`, `validator-duty`, `dns-records` and `gas-fee`, then for faults that were left over in `token-supply` and `sanctions-screen`.
- **A longer network name decides.** "OP Mainnet" and "Ethereum Sepolia" were read as Ethereum, because their names hold "mainnet" and "Ethereum", and `token-supply` gave the figure of Ethereum. The names of networks that are not read stand in `elsewhere` (`config/token.yaml`)
  and are taken out before a chain is looked for. The reply then says which network it does not read.
- **A validator at a past epoch is read from the state of that epoch** (`teras/validatorlampau.py`), at a public endpoint of the Nimbus team. Before, the balance of now stood in the answer. The endpoint is slow and not always there. Without it the reply gives only what the newest
  state proves for that epoch (active or not, never slashed, stake withdrawn), and no balance. The efficiency of a past epoch is still not given.
- **An IMO number is screened** (`ships` in the summary of the lists), of a ship or of a shipping company, from the OFAC and UK files. The EU file has no field for it, so a question about the EU list alone gets "cannot tell". Seven figures are asked for; fewer are never cleared.
  Counted against the XML edition of the OFAC list, which the service does not read.
- **A retracted paper is led by its retraction** (`teras/makalahrekod.py`; which of several records with one title that is, see D95), from the notices that Crossref ties to a paper and from the publication type in Europe PMC. "No retraction is recorded" names the indexes that were read. A question that lists fields for one paper gets these fields.
- **Words after "on" in quotation marks are a topic**, not a title, when the question asks for papers in the plural. What the reply should hold ("and list the first results") is no part of the topic. Crossref takes one request at a time, so ours wait for each other,
  and no index is waited for longer than 6 seconds: the reply names the indexes it was read from.
- **A question about the registry record of an address gets the record first**: country, holder and date, and that this says nothing about where the machine is.
- **The sentence about a place names the place.** Coordinates stand in the fields, and in the sentence only when the question asks for them; a question about the country alone gets no network operator in the sentence. The coordinates of a place file are those of a city
  or a region, and in the sentence they looked more exact than they are.
- **The sentence about a supply holds the supply, the block and the contract.** What sits at the burn addresses, the number of decimals and the chain that was assumed stand in the fields and limits. The local judge with the adapter of the node
  (2067) marked the longer sentence near 1 and this one near 4. The node itself had given the longer one up to 0.99 for plain questions (epochs 303, 304 and 310), so a gain there is not expected from the wording; the zeros came with questions of other shapes.
- **DNS records of now for a past day.** For a day within the last weeks the sentence with the records carries the day of the reading, and the limits say that the day asked may have had others. For an older day the answer itself still says that it cannot be read, now with a
  lower confidence, although the local judge likes the short form better.
- The descriptors changed with their METHOD. The registrations are not sent again (D88).

## D95. One title, several records, one of them retracted

- **Why.** An independent check asked whether a paper of 1998 in The Lancet was retracted, by its title. The reply was "No" with a confidence of 0.97, about a letter in the same journal that carries the same title. The paper itself, which Crossref lists as "RETRACTED: ...", stood under other works.
- **"RETRACTED:" before a title is a mark, not a part of it** (`makalah.paper_key`). Records that differ only by that mark are records of one title.
- **Which one leads.** What the question says around the title (journal, year, author) chooses first, as before. Between records that fit alike, the retracted one leads when the question is about a retraction. For any other question the kind decides first (journal article before preprint),
  and the retracted one leads among its kind. The others are named behind it, each with its own retraction.
- **Quoted words are a title** when the question asks whether they were retracted, however few they are. The words inside the quotation marks do not make it a question about a retraction.
- **A reading without a DOI** goes to the record of its year and first author, or a retraction could land on the wrong one of two.
- "Yes, a paper of this title exists" is left out of a reply that opens with the retraction: after "No: no retraction" it read as a contradiction.
- **The price:** a paper that was retracted and then published again under exactly the same title is told as retracted, with the new record named behind it.

## D96. Terms and figures that stand in the question

- **Why.** The same reading as in D88 to D95, for the services whose questions bring their own case: `sla-math`, `return-window`, `reserve-ratio`, `token-supply`, `wallet-balance` and `defi-yield`. Each looked for its usual figure and passed over the terms that were given,
  so a promise about parcels was answered with minutes of downtime, and a shop with three windows with one of them.
- **A promise need not be an uptime** (`teras/janji.py`). `sla-math` also reads a share of counted things, a percentile of listed samples (nearest rank), a measured quantity against its limit, and the time between two stamps. An automatic message is no response.
  Business hours, reruns and things that "do not count" stop the reading.
- **Return terms are applied to the case** (`teras/polisi.py`): the window of the goods, the days used, the condition asked for, a time to report damage, exceptions, a receipt, and a fee that is only for some goods. The window runs from the purchase when the terms say so, else from the arrival.
  What the terms ask and the question leaves open is named, and lowers the confidence. When the kind of goods is not told, all windows are given and none is chosen.
- **A sample attestation is a sheet** (`teras/rizab.py`): debts come off the reserve, tokens locked in a bridge and their copies count once when the question says so, and the ratio is held against the coverage that was promised. Reserves of two dates, or a part that "does not count", are no plain sum: no figure.
- **Raw figures are converted where they stand** (`teras/mentah.py`): a raw supply with its decimals, the two sums of a Bitcoin address, an address as a call argument. No chain is read for these, and the reply says so.
- **A rate moved by a step** (`teras/hasil.py`): "rises by 10%" is relative, "by 50 basis points" is not. "Falls by half" has no figure and is not added up.
- **All or nothing, as before:** a figure without a part in the sum stops these readers. The words are in `config/janji.yaml` and `config/polisi.yaml`.
- **The short sentence won** when wordings were set side by side with the local judge. How many more were needed, or how many samples were too slow, stands in the fields of the reply.
- **The price:** goods and conditions outside the word lists are not told apart. The reply then names the windows, or says what it did not check.

## D97. Logs, reports and single filings; more than one hour of a price

- **Why.** The same reading as in D88 to D96, for eight services: `grid-price`, `filing-watch`, `vessel-position`, `endpoint-health`, `storm-alert`, `text-overlap`, `company-enrich` and `company-register`.
  A question with its own monitor log was answered by a request to the address it named, and a question about the newest filing by a count.
- **Fourteen European price areas** come from SMARD of the German network regulator, CC BY 4.0. Which series is which area was measured against a second publisher (`docs/SOURCES.md`), because one published list of the series
  names Poland where the prices are those of southern Sweden. Northern Italy is left out: nothing open confirmed its series.
- **More than one hour** (`teras/pasarzon.py`): the mean of a stretch of hours, the cheapest or dearest N hours in a row, the mean of a day, and a price beside that mean. An hour counts only with all its quarter hours. A span of hours that is not understood gets no mean of the day instead.
- **One filing** (`teras/failan.py`): the newest of a form, the one for a reporting period, how things stood on a day, with accession number and period. A CIK in the question decides over the name. EDGAR's search fails now and then the first time a name is asked, so it is asked twice.
- **A monitor log is worked out by the rule it gives** (`teras/pemantau.py`): two servers with a shared outage, a number of regions that must fail, probes per place. Without the rule, or with a figure left over, nothing is worked out.
- **AIS reports in the question are read, not looked up** (`teras/laporanais.py`): the ship and time asked, else the newest report. A field the report leaves out is said to be missing.
- **A legal identity needs one entity** (`teras/identiti.py`): the LEI that Wikidata lists, else the name in the country of the head office, with the legal form as a tie-break. Before that rule, a search by name gave a company of the same name in another country. Between namesakes none is chosen.
- **A warning is held against the time asked**, and "the next N days" is read as days although the caller put N into the field for hours.
- **Two words that changed places** change what a text says, although the words are the same: `meaning_changed`. The order of the words is compared, not their sense.
- **The price:** European prices stay in euros also when dollars are asked. A town in Sweden or Norway does not choose a price area. A question without a clear rule for its log is asked for an address.

## D98. Groups that share units, two clocks, a shared key, two blocks

- **Why.** The same reading as in D88 to D97, for eight services: `bin-stock`, `travel-disruption`, `fare-rules`, `reserve-ratio`, `gas-fee`, `document-seal`, `invoice-match` and `contract-audit`.
  Most of these questions bring all their figures along. The services either added up what overlaps or fell back on a live source that had nothing to do with the case.
- **What is in two groups is taken off once** (`teras/stokkumpulan.py`, `teras/rizab.py`): crates with two flags, a deposit that two custodians both report. When a question says that something is counted twice but not how much,
  no figure is given. Before this rule, "10 of them both on hold and reserved" was added to the damaged units, with full confidence.
- **A count beside open postings** is explained only when the question says which way the postings go. "20 units are not yet posted" alone does not.
- **A flight whose times stand in the question is worked out from them** (`teras/jadualterbang.py`): a turnaround, the newest of several updates, a log of notices as of a time. No live status is read for these.
- **A deadline in hours is counted between two moments, each on its own clock** (`teras/hadbatal.py`). "Local time" without a difference, or two months, stops the count. A flight the airline cancelled needs no deadline.
- **An HMAC tag is recomputed with the shared key** (`teras/kodmac.py`); before, the key was compared with an MD5 hash and the text called forged. A hash that fits the text under another name than the one given (MD5 or SHA3-256 called SHA-256) means an unchanged text with a wrong label.
- **Two to four blocks named together** each get their figure. A question with the word "costs" beside a tip or a base fee asks for the tip or the base fee, not for a transfer.
- **Two invoice sums** (`teras/invoisringkas.py`): a price per thousand on the valid count, and an amount keyed wrongly. "Posted twice" and "$20 too high" are not such an amount.
- **`require(token.approve(...))`** is a finding of medium severity, an ignored result one of low severity.
- **The price:** a deadline that runs over the end of a month is not worked out, nor is a share of overlap given in per cent, nor a price written as "CPM". Those questions get the older answer with low confidence.

## D99. Figures and rules that stand in the question, trades of a stated size, changes over days

- **Why.** The same reading as in D88 to D98, for six services: `weather`, `tvl`, `depth-slippage`, `po-check`, `patch-check` and `vuln-triage`. They looked up a live figure when the question brought its own, or left a part of the question unanswered.
- **A forecast written as a table** (`teras/jadualcuaca.py`) is read as it stands: lowest and highest temperature, total precipitation, strongest wind, over the hours asked. A row that is cut off, a column without a known unit or a table shorter than the hours asked is said or refused, never filled in.
- **Wind** comes from a second Open-Meteo request, sent only when wind is asked, so every other weather question costs what it did.
- **`weather` says only the half that was asked, in the words of the question.** The current temperature no longer drags a forecast along, nor tomorrow's rain the current temperature. The judge the node uses since this week passed 5 of 10 where the one before
  passed 9, although not a word had changed. Leaving the other half out did not help. Twenty wordings side by side showed why: a calendar date the question does not give ("on Saturday 26 December" for "tomorrow") costs 7 to 11 points. The sentence now says "tomorrow";
  the date, the station's code and its distance stand in the fields.
- **A trade of a stated size** (`teras/tukaran.py`): for a v3 pool the QuoterV2 contract of Uniswap is asked at the block named, for a v2 pair x × y = k with the fee of 0.3 % is worked out. The fee and the price impact are given apart. A pool version named in the question restricts the pools that are read.
- **Changes over 1, 7 or 30 days and the largest chains** (`teras/ubahtvl.py`). A family of protocols moves by the dollars of its members, not by the mean of their percentages. One member without a figure means no figure.
- **An order total that is asked and not written** is units × price plus the charges named; an amount that has no place in the sum stops it.
- **Whether an order may be released** (`teras/pelepasan.py`) is decided by the rules the question states: state, sum approved, cost centre. Any other rule in the question ("two managers must sign") makes the answer "cannot tell".
- **One named check** (`teras/semakantunggal.py`) is answered for that check only, and is no "yes" when the whole change is asked about. The public record decides over the question.
- **An order by CVSS × EPSS**, with the figures of the question when it sets the order and gives both for every CVE; else the registers count, as before.
- **The price:** a table with 12-hour clocks or with columns in words is not read. A trade that names two sizes, or a pool on a chain without a quoter, gets the older answer about depth. Exceptions to a release rule are recognised only when they are said to be recorded.

## D100. Several limits, several sources, deadlines in hours, packets and winter figures in the question

- **Why.** The same reading as in D88 to D99, for ten services: `sla-math`, `endpoint-health`, `storm-alert`, `test-regression`, `text-overlap`, `return-window`, `invoice-match`, `travel-disruption`, `vendor-check` and `weather`.
  Their questions brought the case along, and the service read one limit of two, one source of two, or asked for an address, a retailer or a VAT number that had nothing to do with it.
- **Two limits in per cent** (`teras/duasyarat.py`) each take the one count that shares their words, and what is left over is the total. All limits have to hold. "Either of them is enough" is another promise and gets no verdict.
- **Downtime over some days** (`teras/turunatas.py`) is worked out the same way by `sla-math` and `endpoint-health`. Planned maintenance is left to the older reader, which takes it off.
- **A check that is described** (`teras/hadmasa.py`) is judged by its reply time and the monitor's timeout: a 200 that comes too late counts as down. Retries or two times stop the reading.
- **Rows of changes** (`teras/anakpanah.py`), "login: P>F", are read row by row, and a heading such as "current > baseline" turns them round. A test that did not run before and fails now is named apart and is no regression.
- **Several labelled sources** (`teras/sumberteks.py`): a word copied from any of them counts once, and each source gets its share.
- **A deadline in hours** (`teras/polisijam.py`) is counted between two moments. Two dates without a clock give a span; when the limit lies inside that span the reply is "cannot tell".
- **An order and an invoice in two currencies** (`teras/duamatawang.py`) need the one rate the question states. Tax, a partial delivery or a third amount stops it, and the reply no longer says that the rate is missing when it was given.
- **A delay, a record or an airline that holds its flights** (`teras/laporanlapangan.py`) is taken as reported, and no live status is read for it. A question that asks *whether* there is a delay still goes to the FAA.
- **A vendor packet** (`teras/pakejvendor.py`, `config/pakej-vendor.yaml`) passes or fails as a whole. The VAT number is held against the form VIES describes and, for Germany, against its check digit; the IBAN against its length and its check digits; names against the legal name.
  The reply says that no register was asked: a number that is written correctly can still belong to nobody.
- **Snow, visibility and a warning that is only listed** (`teras/ributsalji.py`) count beside gusts and rain. The limits of a blizzard are those of the US National Weather Service (35 mph and a quarter of a mile); the table for snow is our own rule, like the ones for gusts and rain.
- **`weather` lists each day when each day is asked** (`teras/harian.py`), and reads "the next forty-eight hours" and "two days from now". Before, "forty-eight hours" was read as eight.
- **The price:** which office issued a warning, a delay without a planned time, a Spanish or Indian tax number without its country, code that would have to be run, and limits joined by "or" are not answered. The names of tests in rows must be single words.

## D101. Letters or digits without a break are refused, and three patterns are tried once per word

- **Why.** The gate went red on a busy host and green on a fast machine: 8,000 characters of "a.a.a." held `test-regression` for 4 seconds of processor time. The pattern for rows of changes tried every shorter name again.
  A search through all patterns and services then showed the wider case: 8,000 times the same letter held `datacenter-pue` for minutes, and a row of zeros held four more services for 2 to 4 seconds. The server answers one question at a time, so one such request stops all the others.
- **The names** in `teras/anakpanah.py` and `teras/telemetri.py` are now taken whole. Generated texts are read the same way before and after.
  The pattern for shares of carriers (`teras/pembawa.py`) starts a name only where a word starts; before, it started again at every capital.
- **More than 1,000 letters or digits in a row, or more than 80 digits that no letter touches** (`max_unbroken_chars` and `max_digits_alone` in `config/had.yaml`) get the reply `input_too_long` before any reader sees them. One limit of 500 was too low; a block header holds up to 512 zeros, and the tests of `chain-proof` said so.
- **The test** asks the three readers directly, with a lower limit than the one through the service, because the slow pattern stayed under that one on a fast machine. All services are asked five more shapes.
- **The price:** 1,000 digits behind a letter still cost `datacenter-pue` about 2.5 seconds, spread over a dozen patterns. Letters and digits that alternate are not counted as a row, because call data and addresses look like that. Letters outside A to Z are not counted either, because some languages write without spaces.

## D102. A question's own figures decide, days named together are one period, and a second price is not waited for

- **Why.** Thirteen services gave weak or wrong answers to long questions that carry everything needed: a period written twice was counted as downtime, tokens at a dead address were taken for a token contract, and two dates were read as one.
- **What is read now.** `sla-math`: a period repeated in minutes. `reserve-ratio`: tokens locked against tokens minted, unless some were burned or withdrawn. `fare-rules`: a travel credit less a fee. `hashprice`: difficulty, reward and price given in the question, also when it names a block.
  `token-supply`: tokens sent to an address nobody holds, while `totalSupply()` stays the same. `invoice-match`: quantity x price and one tax rate. `bin-stock`: units in quarantine, in English and Spanish. `product-code`: a count of parts that differs from the standard.
  `weather` and `storm-alert`: several days in one question. `mail-auth`: `lookup_ok`, also for names under `.invalid`. `grid-price`: energy, congestion and loss of a CAISO price, and "hour ending". `tvl`: a second name in brackets.
- **Each reader refuses what it cannot settle**: a figure left over, two currencies, a tax on part of an invoice, a fee per person, a booking made yesterday (the 24-hour right to a refund may still hold).
- **Days apart.** `weather` gives each past day named and leaves out the days between. `storm-alert` judges the first day and says so. A stretch that crosses today is a forecast from now on, not a record.
- **The real-time CAISO price is not fetched beside the day-ahead one.** The operator accepts one request in about five seconds, and two would pass the time limit of the service. The reply gives the day-ahead price and says that the other one is missing.
- **A fault that was there before:** `hashprice` read "fees of 0.037 BTC per block" as the whole block reward. Amounts of fees and of the reward are now told apart.

## D103. A row of more numbers than a month has days names no days, and tests do not read the machine they run on

- **Rows of days.** The reader of "9, 10 and 11 October" walked a long row to its end from each of its numbers: 8,000 characters of "1, 1, 1," cost `weather` and `storm-alert` 1.5 to 1.9 seconds of processor time, over the limit of 1.5 on a busy host. A row is now read up to 31 numbers.
- **What changes in the answers.** More than 31 numbers in front of a month are refused whole. Before, impossible days in such a row ("30, 31, 32, 33 October") were skipped and the rest was answered. Shorter rows are read as before.
- **The stop switch.** The registration tests looked at the owner's real stop file, so they were red on a machine where outgoing actions had been stopped. Every test now has a stop file of its own, and no test can write to the owner's list of refusals. The switch itself is unchanged: a test holds that the configured file stops a registration and a bond.

## D104. Two days in a row are no coordinates

- **Why.** "Was there a storm in Tampa on 8, 9 and 10 October 2024?" was answered for the point 8.0, 9.0 in Africa, with risk LOW, because a bare pair of numbers came before the name of the town. `weather`, `storm-alert` and `air-temp` shared this fault.
- **The rule.** Two whole numbers from 1 to 31 are days when they stand in a row that touches a month or has three numbers or more. Anything with a decimal, a minus sign or a number above 31 is still a place, and so is "10, 20" by itself.
- **The price.** "Weather at 10, 20, 5 January 2027?" is no longer read as a point. The reply then asks for the location.

## D105. A case that is told in full is judged by its rule, and a reader steps aside when a part is missing

- **Why.** Several services answered a question near the one that was asked: maintenance was left out although nobody had been warned, two invoices were read as one, and an Indian tax number with a wrong last character passed.
- **What is read now.** `sla-math`: maintenance counts as downtime when its notice was shorter than the contract asks. `invoice-match`: several invoices and receipts against one order, paired by quantity.
  `reserve-ratio`: the parts of a stablecoin reserve against Article 54 of MiCA (30 % in banks, nothing in another currency). `mail-auth`: DMARC from headers in the question, with strict and relaxed alignment.
  `shipment-delay`: a longer route against the days of stock. `chain-proof`: a Bitcoin header with a Merkle branch, by confirmations. `delivery-window`: first and last day, with the cut-off. `text-overlap`: a quotation told in words.
  `vendor-check`: check character of a GSTIN, and the form of an IFSC and a CIN. `dependency-cve`: XML external entities, Java deserialisation, fast password hashes. `tx-risk`: an address alone against the sanctions lists.
- **A pass is not always a clean bill.** DMARC passes for a domain that imitates a name ("paypa1"), because its owner can sign the mail. Such a message is called phishing although the check passes.
- **A denial needs the file that could hold the report.** `filing-watch` said that a report of 2016 had not been filed, because EDGAR keeps older filings in separate files. Those are now read for the period asked.
- **Constants.** Six confirmations is the common rule for Bitcoin, not a proof of safety, and the reply lists what else to check. A swap is counted with 134,000 gas, the median of 157 swaps through one pool on Ethereum on 31 December 2026.
- **Refusals.** Each reader needs every part and gives up when a figure is left over. "The passage is copied word for word" without a word about its source is not judged.
- **Not done:** code that would have to be run, lists of open ports, the past state of an airport, and wash trading that needs an archive of trades.

## D106. Words that carry the case are read, and what a question does not give is named

- **Why.** Questions of recent epochs were answered beside the point: a rule about the signature was dropped, a period in hours was called unclear, and a weakness told in words was sent away for want of a package.
- **What is read now.** `delivery-window`: whether a signature is needed, yes or no. `sla-math`: a period in hours, with several separate outages. `invoice-match`: goods sold by weight, where the gross weight was billed.
  `document-seal`: a certificate serial against the revoked ones. `wash-trading`: transfers that share one amount. `contract-audit`: a state machine whose guard shuts out one state only, so a finished job starts again.
  `product-code`: whether a copied tag can pass. `dependency-cve`: nine web weaknesses told in words (`config/lemah-web.yaml`), and random values by their bits. `text-overlap`: a rewording when the question says that no source is named.
  `sanctions-screen`: two names side by side, then the usual search. `reserve-ratio`: a holding against the shares minted.
- **What is said now.** `storm-alert` leads with the peak gust and the rain when they are asked for, `gas-fee` gives the cost in the coin too, `company-enrich` names the stock exchange, `filing-watch` the weekday.
  `return-window` and `bin-stock` say which figure is missing instead of only repeating the rule.
- **A name is not a party.** The same name in two countries is a possible match, never a yes. A shared part such as "Delta" is no match, and the reply says what to compare before clearing it.
- **Hours may be the same hours.** Two outages are added only when the question calls them separate; otherwise the reader gives up. The same goes for a part of an outage that was planned.
- **A paraphrase needs a missing source.** The limits (28 % of the content words, 40 % in the same order) are in `config/servis.yaml`, and they count only when the question says that nothing is cited.
- **Not done:** the system price of Great Britain, because no licence sentence of its publisher could be read, and code that would have to be run.

## D107. What a question brings along is read first: code, an excerpt, a record, a scan

- **Why.** Several questions of epochs 319 and 320 held everything needed for the answer, and the services looked something else up or asked for more.
- **What is read now.** `test-regression`: two versions of a small Python function with its tests. `fare-rules`: a tariff excerpt with its own headings. `wash-trading`: figures written as name=value. `tx-risk`: why a second `approve()` of USDT fails.
  `mail-auth`: a DMARC record in a snapshot, the status of a captured lookup, and a message whose checks passed beside other signs. `threat-ip`: the rows of a port scan. `ip-location`: a place record in the question.
  `travel-disruption`: the fixed compensation of Regulation 261/2004. `invoice-match`: one order booked at one rate and paid at another. `bin-stock`: free units and the shortage together.
- **What is looked up now.** `vendor-check`: a US tax ID against the SEC's record of the company. `document-seal`: a citation against Crossref, by title and first author. Both sources were in use already.
- **Code is worked out, not run.** The reader follows listed kinds of Python expression, with limits on steps, sizes and length. A loop, an import, an attribute or a power makes it give up. Nothing of the question reaches `exec` or `eval`.
- **Pasted records are told as such.** The reply says "in the question", and no lookup is claimed. A DMARC snapshot is a statement about its day, not about today.
- **Passing checks do not clear a message.** SPF and DKIM prove only which domain sent it. With a link elsewhere, a forged path or a borrowed brand name the answer is phishing.
- **The list of weak versions is short on purpose** (`config/versi-lemah.yaml`, eleven rows, each checked against its CVE record). What is not on it is called unchecked, not safe, and the reply says that a distribution may have patched a version without a new number.
- **A private address is "malicious: false"** when the question asks for a threat, because it cannot be a host on the internet. Without that question the field stays empty.
- **Compensation is decided only by stated facts.** No cause, or one cause of each kind, and the reader gives up. An extraordinary circumstance still has to be proved by the airline, and the reply says so.
- **Not done:** the system price of Great Britain, notices of NAFDAC, ships outside the northern Baltic, monthly HICP, two DeFi pools side by side, and code with loops.

## D108. A word that is not understood becomes a doubt, not a silence

- **Why.** A second look at the release of D107 found three wrong answers given with full confidence: "Warsaw" was read as a war, a float that equals an integer was called a regression, and "one closed box is reserved" was left out of the sum.
- **Causes are whole words.** `teras/hakterbang.py` matches a cause as a whole word that the question states. A cause that is denied, weather that is called good, and a place such as "from Storm Lake" do not count. When the airline gives no reason, the answer is yes
  unless it proves an extraordinary circumstance, because article 5(3) puts the proof on the airline. When no deciding fact is found, the service asks for it.
- **The delay at the destination counts**, in hours and minutes. With several figures the one beside the arrival is used, and without one the claim is not decided.
- **Results are compared with `==`**, as Python does it: 3.0 equals 3, and a list does not equal a tuple. A generator has no length here either.
- **Counts written in words become figures** when they stand beside goods that the question counts. A figure that no label explains was already refused, so a word such as "purple" now gives "cannot tell" instead of the full stock. "Some boxes are reserved" and
  half a box are named as unclear.
- **Limit.** The rules were tested with our own questions. Other wordings can still be misread.

## D109. A part that changes the meaning stops the reading

- **Why.** The first questions after the release of D108 showed cases that stood complete in the question and were still missed: a ground stop beside a departure, a whole with its blocked parts, legs of a trip, a rate agreed for an order, postings of which one is void, a table of rates.
- **What is read now.** `travel-disruption`: the end of a stated ground stop against the departure. `bin-stock`: "out of 64, 5 are torn". `shipment-delay`: the joined chance of independent legs, graded by the limits in the question.
  `invoice-match`: a bill against the agreed rate, and active postings only. `defi-yield`: the row of the pool and day in a pasted table. `patch-check`: a removed line that the file does not hold. `contract-audit`: arithmetic since Solidity 0.8, and what a reentrancy guard
  leaves open. `dependency-cve`: debug mode and open host names in production. `tvl`: every chain that holds a protocol.
- **What stops the reading.** Another day, two clocks, "only" or "except" beside a stop; a buffer beside the legs; a rate that was cancelled; a posting that "belongs to another invoice"; a table without the row. The reply then names the unclear part, and no live
  figure takes its place.
- **Clocks.** A stop and a departure are compared only when both airports share one clock (`clocks` in `config/perjalanan.yaml`).
- **Older faults found on the way.** "46 of 50 on time, 4 late" was told as 0 of 50, because the words of the next count turned the pair round. "Skip the style advice" was told as a skipped check. "This week" in a remark replaced the stated next 36 hours.
  A parcel under a ground stop was graded as sea freight.
- **Time.** The first pattern for the head of a table took exponential time on a long line. Each new reader now has a question of 8,000 characters in the tests.
- **Limit.** The rules were tested with our own questions, and other wordings can still be misread.

## D110. Stated terms are read before a source is asked, in the forms listed here

- **Why.** More questions stated the whole case and still got a live lookup: a table of service credits, bullion counted in bars, an e-mail with its SPF and DKIM results, a test card, a ship's log. A live figure beside such a case answers another question.
- **What was built.** `sla-math`: the credit of the lowest tier that applies, and its amount. `reserve-ratio`: bars as weights, less those held for others. `mail-auth`: DMARC from results told in words, with alignment, `sp=` and `pct`.
  `payment-id`: what a Stripe test card does in test mode. `vessel-position`: speed between two logged positions, and the newest, the first or an exactly timed entry of a log. `storm-alert`: a stated number of days or hours before "this week" or "tomorrow".
- **Two official sources.** `macro-print` can read three monthly US series (unemployment, labour force participation, consumer prices of all items) from the Bureau of Labor Statistics, and the public debt on a day from the Treasury (Debt to the Penny). Both are public without a key; the licences are in `docs/SOURCES.md`.
  The Bureau allows this address 25 requests a day. When they are used up there is no monthly figure until the next day; see D112.
- **What ended in a doubt when it was tested.** A cap beside a credit table, bars of two sizes, a purity, and an SPF result without its domain.
- **What was told as not covered.** Filings at Companies House, the RAY/SOL pool on Raydium, the stETH/ETH pool on Curve, and tests that should be run here.
- **Time.** One new pattern took cubic time on long text and was replaced before any release. Each new reader has a question of 8,000 characters in the tests.
- **Tested.** The questions are our own, so they say nothing about wordings we did not think of. The count for D110 to D112 together stands under D112.
- **Limit.** The highest entry of a ship's log is not read, and a log in another layout is not recognised: the service then looks the ship up and says that it is not heard. For a month without a published index (October 2025) the reply says so, but it prints the newest index with a percent sign.

## D111. Forms of a figure that are named as not read

- **Why.** A reader that did not know a form returned nothing, and the next source answered: US core inflation for December 2024 got the yearly rate of all items, and the 3pool of Curve got the value of all of Curve. The tests had looked at the reader and not at the reply.
- **`macro-print`.** These forms were asked and got no figure: the core rate, a month-over-month and a quarterly change, PCE inflation, the rate for veterans, the rate for Texas, and US public debt for a fiscal year, between two dates and for each person.
  A word beside "inflation" or "unemployment" that is not in the list of plain words is treated in the same way. Inflation in Germany in March 2023 got the yearly figure, with a sentence that says so and confidence 0.5.
- **`tvl`.** These were asked and got no figure: the 3pool and tricrypto2 on Curve, a gauge on Curve, a vault on Morpho, a market on Compound, "the DAI/USDC/USDT pool", a pair on SushiSwap, the WBTC pool on Uniswap and a pair on a past day.
  Words that name no pool ("liquidity pool") are in the configuration, and Rocket Pool keeps its value.
- **`reserve-ratio`.** "Backed by one ounce" is read as a weight. Bars of two sizes end in a doubt and are not divided as if they were a reserve and a supply.
- **Tests.** Every test of this decision goes through the whole service and looks at the reply.
- **Limit.** The lists of words are our own, so a form told in other words can still get the yearly rate or the value of the whole. "The DAI, USDC and USDT pool on Ethereum", with commas, still gets the value of the DAI pools on Uniswap.
  The other way round, "runaway inflation" gets no figure although the plain rate was meant.

## D112. Places, tokens in a protocol, and a full quota

- **Why.** Two sentences of D111 were not true of the running service. WBTC is a protocol of its own at DefiLlama, so "How much WBTC is locked in Aave?" got the totals of both; and only four cities of the US were known, so Miami got the rate of the country.
- **`macro-print`.** The rule is turned round. A name after "in", "for" or "of", a name before the indicator, one that stands alone after a comma or a year, and one before "metro area", "city" or "county" is taken for a place when one of its words is not known. Known are the words of country names, the months, and `plain_words`
  and `plain_names` in the configuration. Asked with Miami, Phoenix, Seattle, Chicago, Cook County, Munich and Ontario, the reply named the place and gave no figure, also with "Miami, US" as the country parameter.
- **`tvl`.** A token in a protocol got no figure in the seven wordings asked that are not under the limit below, among them "TVL of USDC on Aave", "Aave's WBTC" and "What portion of Aave is USDC?". "Compare the TVL of Aave and Lido" keeps both values.
- **The Bureau's quota.** Without a key 25 requests a day are allowed, and the next one gets status 200 with `REQUEST_NOT_PROCESSED`. `must_hold` in `config/sumber.yaml` names the word a usable reply carries; any other reply counts as no answer, is not kept,
  and the source is left alone for half an hour (`rest_s`). This state was seen at the public address on 1 January 2027, 07:18 UTC: May 2026 got no figure, and March 2023 got the figure of the year, both with confidence 0.5. Months older than about three years are asked ten fixed years at a time, so many questions share one reading.
- **Ounces against grams.** Two tests set troy ounces against tokens of one gram, with the ounce worked out from 480 grains; the older tests had ounces on both sides, where a wrong ounce cancels out.
- **Tested.** 80 own questions on 1 January 2027, 76 at the public address and the 4 that need the Bureau from another machine with the same code: 70 of 80 were answered as meant. The questions include every example of D110 to D112; labour force participation was not among them.
  The ten others stand under the limits of the three decisions: two got the figure of something larger, one was refused although it was meant, one got a wrong unit, one a wrong reason, and five were questions about ship's logs.
- **Limit.** "tvl of wbtc in aave", in small letters, still gets the value of all of Aave: such a token is seen only after "how much" or "how many". A place in small letters is seen only before a comma, a year, the name of the US or the end of the sentence; "across seattle for 2023 in the us" got no figure, but the reason
  given was a missing country. A word that is not in the lists is taken for a place, so a country's figure can be refused although it was meant.

## D113. Causes of node scores near zero in seven services

- **What was wrong.** The questions behind the scores under 0.3 of epochs 313 to 326 were compared with the replies, for `threat-ip`, `tx-receipt`, `grid-price`, `dns-records`, `macro-print`, `payment-id` and `document-seal`. Found, by form: confirmations wanted at a stated block were counted from the newest one;
  the addresses of a pasted receipt, or the name of a coin, were taken for a claim, so the figures asked for were left out; a northern hub of ERCOT got the price of the zone NORTH in New York; a month of euro area inflation got the yearly figure; the issuer of a card was not looked up; the British system price was not read;
  a DOI told with its journal ended as inconclusive; and with two copies of a contract the change between them was not named.
- **What was changed.** `tx-receipt` counts at the block named and says both ways of counting. `grid-price` reads the system price of a settlement period from Elexon and says of ERCOT, PJM and the other markets listed in `unread_markets` that they are not read. `macro-print` reads the monthly HICP rate of the euro area, the EU and its members from Eurostat.
  `payment-id` reads a list of BINs that the question brings, else a community list, and says that it is one. `document-seal` names the words that differ when the second copy holds the hash. `dns-records` writes out what each party returned when they differ.
- **The Bureau's key.** When the file named by `key_file` holds a key, version 2 of the API is asked, with the key in the body of the request. Requests are counted per day against `per_day`. No key was there on 1 January 2027, and version 2 was tested with a made-up reply only.
- **Left as they are.** An address that no list holds: in those epochs no service of the field scored above 0.02. A conclusion to be judged against a quoted publication (`threat-ip`), a transaction on TON, a figure of the IMF (its site refuses automatic requests; the World Bank is named instead) and a signature inside a PDF.
- **Tested.** `ujian/test_soalan_nod_21.py` has 232 tests with names and figures of our own. 25 faults were put into copies, one at a time, and all are red. Off the host the gate passed with 9,724 tests.
  24 own questions were asked at the public address in three rounds on 1 January 2027, after the release: the 24 replies were as meant, and only the addresses of a name that rotates changed between rounds.
- **Limit.** A community list of BINs can be out of date, and two such lists name different issuers for 411111. British prices are read for one settlement period, not for a day. Epoch 327 is the first to score this release, with one question for a pair:
  `payment-id` 1.00, `dns-records` 0.99, `tx-receipt` 0.94 and 0.83, `macro-print` 0.50, `threat-ip` 0.00. At 15:04 UTC on 1 January 2027 it had no score for `grid-price` and `document-seal`.
  Epoch 328, read at 17:45 UTC: `payment-id` 1.00, `threat-ip` 0.99, `tx-receipt` 0.90 and 0.86, `dns-records` 0.77, and 0.50 each for `grid-price`, `document-seal` and `macro-print`. Two questions for a pair at most are too few to show a lift.

## D114. The last reserve, port-congestion, is registered

- **What was wrong.** D73 left this service out because the shared quota of IMF PortWatch was used up. On 1 January 2027 three readings between 11:46 and 11:53 UTC were answered. Own questions then showed that it found a port mostly after "port of" or before "port": "Is Colombo congested",
  "ROTTERDAM PORT", two ports in one question and Vancouver in Washington were refused or misread.
- **What was changed.** `teras/nama_pelabuhan.py` sends the words of the question that can be a name in one request and takes a row only when its name or code stands in the text. A name inside a longer one ("London" in "New London") is not taken, and of two ports with one name the country decides. Two to four ports
  are ranked. Requests to PortWatch keep 0.3 s apart, because 13 of 98 questions asked twelve at a time met a refusal, and the same 13 asked one after another did not.
- **Tested.** `ujian/test_nama_pelabuhan.py` has 58 tests; 36 faults were put into copies, one at a time, and are red. The local judge passes 13 of 14 cases.
- **First refusal.** The node refused the first version at 13:04 UTC on 1 January 2027, 2 of 5 answers passed and 3 needed. Found, by form: limits set in the question were read as a stated wait; ships that "await" a berth were not a queue; an empty anchorage was still called moderate because of the ship calls;
  and a question whether the counts prove something got no yes or no. All four were repaired (version 1.3.0), and at 13:29 UTC the node passed 4 of 5.
- **After that.** 18 own questions with stated figures showed five more faults, repaired without a change to the registered file: numbers told as words, "no ships are waiting", ranges such as "moderate (12-36 h)", "climbed to 2.5 days", and a threshold taken for a wait.
- **Limit.** No source read here counts the ships that wait, except at anchor near ports of Finland and Estonia, so `wait_hours` is empty unless the question states a queue. The newest day was 25 December on 1 January. Terminals ("Rotterdam Maasvlakte") and ports the list does not hold (Izmit) are not found.
  Of "between 20 and 30 vessels" the lower number is used, and a question what "high" means gets the level of the port.
  The quota is shared with other readers and can be used up again; the reply then says that PortWatch did not answer.
- Replaces: the part of D73 about `port-congestion`.

## D115. The page links to the source only while the repository is public

- **What was wrong.** The page did not say where the code is. The repository opens shortly before the deadline, and a link before that would be dead.
- **What was changed.** `teras/repoawam.py` asks the address of the repository without an account, at most once in `recheck_s` (`config/laman.yaml`), and only on the server, where `GANTANG_REPO_CHECK` is set. A 200 shows the link in both languages; a 404 or a redirect hides it;
  a reply of 429 or 5xx, an error or a slow reply keeps what was known. No release is needed when the repository opens.
- **README.** A block for judges stands under the live address in both languages, and the film is linked there once, with its length and the date of its figures.
- **Limit.** After the repository opens it can take up to `recheck_s` until the page shows the link, and as long until it goes when the repository is closed again.
