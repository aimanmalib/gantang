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

The server access log is switched off in code because it would contain the question. One line per request keeps the service name, the verdict and the time. An
internal error logs its type and position only.

## D8. An amount without a place lowers the confidence

`invoice-match` reads free text with fixed rules, and a rule can meet a sentence it does not fit. Every amount in the question is therefore marked when it takes part
in the calculation. If one is left over, the reply uses the rule `unplaced` in `config/had.yaml` instead of `computed`, and names the amount in the answer and in
`limits`. An open ledger balance is compared with the invoice less the payments, because a balance that ignores a payment is an error even when it equals the invoice.

`teras/invois.py` holds the totals and the reasons for a difference; `servis/invoice_match.py` keeps the line match and the wording of the reply.
