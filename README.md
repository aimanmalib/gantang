<p align="center"><img src="brand/logo-512.png" width="112" height="112" alt="Gantang"></p>

<h1 align="center">Gantang</h1>

<p align="center"><a href="https://github.com/aimanmalib/gantang/actions/workflows/ci.yml"><img src="https://github.com/aimanmalib/gantang/actions/workflows/ci.yml/badge.svg" alt="CI"></a> <a href="LICENSE"><img src="https://img.shields.io/badge/licence-Apache--2.0-181818" alt="Licence: Apache-2.0"></a></p>

<p align="center"><b>Small services that work out the answer and show how.</b> · <i>Servis kecil yang mengira jawapannya dan menunjukkan caranya.</i><br>
<a href="https://gantang.aimanmalib.com/">Live demo</a> · <a href="#ask-one">Ask one</a> · <a href="#what-the-network-decided">Services</a> · <a href="#limits">Limits</a> · <a href="docs/SOURCES.md">Sources</a> · <a href="README.ms.md">Bahasa Melayu</a><br>
Built in Malaysia by <a href="https://aimanmalib.com">Aiman Malib</a> · <a href="https://sasateguh.com">Sasa Teguh</a></p>

<!-- figures:headline -->
59 small services for the Telegraph network. Each one computes its answer from the figures in the question, or reads it from a named public record.

Every reply gives the method and what the answer leaves out. A reply read from a record also names the source and the time it was read.
<!-- /figures -->

<p align="center"><img src="docs/images/screenshot-desktop.png" width="640" alt="The page on a desktop: a question about an invoice, a wooden measure with one grain for each service, and the live reply that the invoice reconciles"> <img src="docs/images/screenshot-mobile.png" width="185" alt="The same question and reply on a phone"></p>

Entry for the **Telegraph Season II Hackathon: Part 2**, track Miners / Providers.

Live: https://gantang.aimanmalib.com · Evaluator adapters: https://github.com/aimanmalib/gantang-penilai

**Judges, two minutes.** 1. Ask a service with the `curl` under "Ask one": no key, no wallet. 2. Open any registration in the table under "What the network decided" to read the node's own record. 3. Watch: ▶︎ [demo video, 2 min 39 s](https://youtu.be/9ZrYU2tZSmw), with the figures of 28 December 2026. 4. Repeat the tests with `bash scripts/gate.sh`.

## Ask one

No key and no wallet:

```sh
curl -sG https://gantang.aimanmalib.com/m/invoice-match --data-urlencode \
  'question=Invoice INV-1042 is for $12,500.00. The ledger shows $12,000.00 posted and a credit memo for $500. Does it reconcile?'
```

The reply is JSON with the answer in one sentence, the method, the evidence and the limits. The answer to this one:

> Yes. The invoice reconciles: the ledger amount USD 12,000.00 equals the invoice USD 12,000.00 (USD 12,500.00 less credit USD 500.00).

Every service in the table answers at `/m/<service>` in the same way, and the [page](https://gantang.aimanmalib.com/) has a question ready for each. Through the network, use the tool
`telegraph_ask_miner` of the Telegraph MCP server and name the registration, for example 7138.

## What the network decided

<!-- figures:node -->
On 1 January 2027, 17:45 UTC the public node reported 59 registrations from my wallet: 55 active, 0 waiting for a decision and 4 refused. The node tests each service with its own questions. 37 pairs of service and intent passed. For 22 more the node wrote "inconclusive" with 0 questions asked, and 0 are in its queue or being tested. Those services are active and can be routed to, and the table gives my own check for each.
<!-- /figures -->

<!-- figures:scores -->
After the test the node keeps asking. In each epoch, a few hours long, it asks a pair one question and scores the answer from 0 to 1. The table is sorted by the mean of each pair's newest epochs, at most 10, with the number of epochs in brackets. An epoch without a score is left out and does not count as 0. Read on 1 January 2027, 21:11 UTC, over epochs 293 to 329: 57 of 59 pairs of active services have a score, 15 with a mean of 0.5 or more and 42 below it. A low mean says that the node judged most of those answers wrong or not good enough, even where all my own cases pass.
<!-- /figures -->

<!-- figures:table -->
| Service | Intent | Registration | Node's test | Node's score | My latest check |
|---|---|---|---|---|---|
| **`cve-score`**<br>Recomputes the severity score of a known vulnerability from its vector. | `CVE_LOOKUP_CVSS` | [7181](https://devnode.telegraphprotocol.com/api/miners/7181/validation) | approved, 2 of 2 | 1.00 (10) | 11 of 11 cases; foundation 10/10 |
| **`tls-cert`**<br>Connects to the site and checks the chain, the dates and the name. | `SSL_VERIFICATION_CERT` | [7151](https://devnode.telegraphprotocol.com/api/miners/7151/validation) | approved, 2 of 2 | 1.00 (10) | 14 of 14 cases; foundation 10/10 |
| **`coin-price`**<br>Reads a coin's price from its feed contract beside a market list, now or on a past day. | `CRYPTO_PRICE_USD` | [7755](https://devnode.telegraphprotocol.com/api/miners/7755/validation) | approved, 1 of 1 | 0.99 (10) | 18 of 18 cases; foundation 10/10 |
| **`fx-midrate`**<br>Reads the mid-market rate and compares it with central banks. | `FX_NOW_EUR`<br>`FX_NOW_CAD`<br>`FX_NOW_SEK`<br>`CURRENCY_EXCHANGE_CONVERT` | [7139](https://devnode.telegraphprotocol.com/api/miners/7139/validation) | approved, 1 of 1<br>approved, 1 of 1<br>approved, 1 of 1<br>approved, 2 of 2 | 0.92 (10)<br>none<br>0.92 (10)<br>0.92 (10) | 12 of 12 cases; foundation 10/10 |
| **`us-share`**<br>Reads a US share's price from its feed contracts and says whether the market is open. | `STOCK_PRICE_US_EQUITY` | [7768](https://devnode.telegraphprotocol.com/api/miners/7768/validation) | approved, 1 of 1 | 0.89 (10) | 15 of 15 cases; foundation 10/10 |
| **`air-temp`**<br>Gives the temperature of a place now, with the nearest station's reading beside it. | `WEATHER_CHECK_TEMPERATURE` | [7756](https://devnode.telegraphprotocol.com/api/miners/7756/validation) | approved, 1 of 1 | 0.87 (10) | 13 of 13 cases; foundation 10/10 |
| **`payment-id`**<br>Tests card, IBAN and routing numbers with their check digits. | `PAYMENT_METHOD_VERIFY_GENERAL` | [7262](https://devnode.telegraphprotocol.com/api/miners/7262/validation) | inconclusive, 0 asked | 0.70 (10) | 16 of 16 cases; adapter 1717 11/11 |
| **`token-supply`**<br>Reads the total supply at a numbered block and the burned part beside it. | `TOKEN_TOTAL_SUPPLY_VERIFY_GENERAL` | [7149](https://devnode.telegraphprotocol.com/api/miners/7149/validation) | approved, 5 of 5 | 0.63 (10) | 21 of 21 cases; adapter 2067 3/11 (below my mark of 8) |
| **`document-seal`**<br>Recomputes the hash of a text or file and checks its signature. | `DOCUMENT_AUTHENTICITY_GENERAL` | [7173](https://devnode.telegraphprotocol.com/api/miners/7173/validation) | inconclusive, 0 asked | 0.61 (10) | 21 of 21 cases; adapter 1528 12/14 |
| **`tx-receipt`**<br>Says whether a transaction went through, what it moved and what it cost. | `ONCHAIN_TX_LOOKUP_GENERAL`<br>`CRYPTO_TRANSFER_VERIFY_GENERAL` | [7266](https://devnode.telegraphprotocol.com/api/miners/7266/validation) | approved, 3 of 4<br>approved, 2 of 3 | 0.73 (10)<br>0.47 (10) | 15 of 15 cases; adapter 2910 9/10 |
| **`threat-ip`**<br>Names the blocklists that hold an address and the attacks reported. | `THREAT_IP_REPUTATION_GENERAL` | [7270](https://devnode.telegraphprotocol.com/api/miners/7270/validation) | inconclusive, 0 asked | 0.55 (10) | 19 of 19 cases; foundation 14/14 |
| **`dns-records`**<br>Asks the zone's own servers and two public resolvers, and shows any difference. | `DNS_RECORD_LOOKUP_GENERAL` | [7140](https://devnode.telegraphprotocol.com/api/miners/7140/validation) | approved, 3 of 3 | 0.54 (10) | 16 of 16 cases; adapter 2863 12/12, adapter 3337 12/12 |
| **`vuln-triage`**<br>Puts vulnerabilities in the order to fix them, by a fixed table. | `VULNERABILITY_TRIAGE_GENERAL` | [7182](https://devnode.telegraphprotocol.com/api/miners/7182/validation) | inconclusive, 0 asked | 0.50 (10) | 15 of 15 cases; adapter 2851 11/12 |
| **`grid-price`**<br>Reads the wholesale price of power for a zone and hour. | `GRID_POWER_PRICE_GENERAL` | [7258](https://devnode.telegraphprotocol.com/api/miners/7258/validation) | approved, 3 of 3 | 0.46 (10) | 22 of 22 cases; adapter 3285 10/11 |
| **`mail-auth`**<br>Reads the records that stop others from sending mail in a domain's name. | `EMAIL_SECURITY_GENERAL` | [7259](https://devnode.telegraphprotocol.com/api/miners/7259/validation) | approved, 3 of 4 | 0.45 (10) | 21 of 21 cases; adapter 947 11/11 |
| **`company-register`**<br>Gives the legal name, number, status and address on the register. | `CORPORATE_REGISTRY_LOOKUP_GENERAL` | [7150](https://devnode.telegraphprotocol.com/api/miners/7150/validation) | inconclusive, 0 asked | 0.43 (10) | 18 of 18 cases; adapter 2519 11/12 |
| **`text-overlap`**<br>Measures how much of one text stands word for word in another. | `PLAGIARISM_DETECTION_GENERAL` | [7176](https://devnode.telegraphprotocol.com/api/miners/7176/validation) | inconclusive, 0 asked | 0.43 (10) | 17 of 17 cases; adapter 2524 12/12 |
| **`endpoint-health`**<br>Makes three timed requests and reports the code and response time. | `SERVER_UPTIME_MONITOR_GENERAL` | [7269](https://devnode.telegraphprotocol.com/api/miners/7269/validation) | approved, 5 of 5 | 0.42 (10) | 19 of 19 cases; adapter 2520 12/12 |
| **`validator-duty`**<br>Reads the status, balance and penalties of an Ethereum validator. | `VALIDATOR_PERFORMANCE_VERIFY_GENERAL` | [7171](https://devnode.telegraphprotocol.com/api/miners/7171/validation) | approved, 3 of 3 | 0.42 (10) | 13 of 13 cases; adapter 2501 10/10 |
| **`travel-disruption`**<br>Reads ground stops at US airports and the status of London lines. | `TRAVEL_DISRUPTION_GENERAL` | [7265](https://devnode.telegraphprotocol.com/api/miners/7265/validation) | inconclusive, 0 asked | 0.42 (10) | 26 of 26 cases; adapter 1729 14/16 |
| **`macro-print`**<br>Gives a country's figure for a year, with the date it was released. | `MACRO_ECONOMIC_INDICATOR_GENERAL` | [7179](https://devnode.telegraphprotocol.com/api/miners/7179/validation) | approved, 3 of 4 | 0.41 (10) | 19 of 19 cases; adapter 3136 14/14 |
| **`hashprice`**<br>Works out what a unit of mining power earned at a given block. | `MINING_HASHPRICE_VERIFY_GENERAL` | [7260](https://devnode.telegraphprotocol.com/api/miners/7260/validation) | approved, 3 of 3 | 0.41 (10) | 15 of 15 cases; adapter 2411 7/11 (below my mark of 8) |
| **`sanctions-screen`**<br>Compares a name with the US, EU, UK and UN lists. | `SANCTIONS_SCREENING_MATCH_GENERAL` | [7169](https://devnode.telegraphprotocol.com/api/miners/7169/validation) | inconclusive, 0 asked | 0.39 (10) | 23 of 23 cases; adapter 2417 14/14 |
| **`test-regression`**<br>Compares two runs test by test and names what broke. | `REGRESSION_VERIFY_GENERAL` | [7145](https://devnode.telegraphprotocol.com/api/miners/7145/validation) | inconclusive, 0 asked | 0.37 (10) | 20 of 20 cases; adapter 3056 11/12 |
| **`port-congestion`**<br>Compares ship calls this week with the year and estimates the wait. | `LIVE_PORT_CONGESTION_GENERAL` | [7971](https://devnode.telegraphprotocol.com/api/miners/7971/validation) | approved, 4 of 5 | 0.36 (1) | 18 of 18 cases; adapter 3014 13/14 |
| **`dependency-cve`**<br>Finds the known vulnerabilities of a package version and the version that fixes them. | `SECURITY_REVIEW_GENERAL` | [7184](https://devnode.telegraphprotocol.com/api/miners/7184/validation) | inconclusive, 0 asked | 0.34 (10) | 17 of 17 cases; adapter 2860 14/14 |
| **`paper-search`**<br>Merges three indexes of research papers and removes doubles. | `ACADEMIC_SEARCH_GENERAL` | [7183](https://devnode.telegraphprotocol.com/api/miners/7183/validation) | inconclusive, 0 asked | 0.32 (10) | 12 of 12 cases; adapter 1197 9/10 |
| **`wallet-balance`**<br>Resolves the name and reads the balance at a numbered block. | `WALLET_BALANCE_CHECK_GENERAL` | [7261](https://devnode.telegraphprotocol.com/api/miners/7261/validation) | approved, 5 of 5 | 0.31 (10) | 21 of 21 cases; adapter 965 9/10 |
| **`delivery-window`**<br>Reads the carrier's published transit time and counts the days. | `DELIVERY_WINDOW_VERIFY_GENERAL` | [7257](https://devnode.telegraphprotocol.com/api/miners/7257/validation) | inconclusive, 0 asked | 0.30 (5) | 15 of 15 cases; adapter 1873 8/10 |
| **`tx-risk`**<br>Adds up named warning signs of a transaction into one score. | `TRANSACTION_RISK_GENERAL` | [7425](https://devnode.telegraphprotocol.com/api/miners/7425/validation) | approved, 3 of 3 | 0.29 (10) | 18 of 18 cases; adapter 2610 10/10 |
| **`reserve-ratio`**<br>Reads the reserve attested for an asset and compares it with the supply. | `ASSET_RESERVE_ATTESTATION_GENERAL` | [7256](https://devnode.telegraphprotocol.com/api/miners/7256/validation) | approved, 4 of 5 | 0.29 (10) | 26 of 26 cases; adapter 1446 14/14 |
| **`defi-yield`**<br>Splits a pool's yield into base and rewards, with its size. | `CRYPTO_YIELD_RATE_GENERAL` | [7175](https://devnode.telegraphprotocol.com/api/miners/7175/validation) | approved, 3 of 4 | 0.28 (10) | 18 of 18 cases; adapter 2885 10/11 |
| **`sla-math`**<br>Works out uptime, the downtime allowed and the minutes over it. | `SLA_COMPLIANCE_GENERAL` | [7263](https://devnode.telegraphprotocol.com/api/miners/7263/validation) | approved, 3 of 5 | 0.27 (10) | 31 of 31 cases; adapter 2889 18/18 |
| **`tvl`**<br>Gives the value held in a protocol, chain or pool, today or on a past day. | `TVL_LOOKUP_GENERAL` | [7267](https://devnode.telegraphprotocol.com/api/miners/7267/validation) | approved, 4 of 5 | 0.26 (10) | 20 of 20 cases; adapter 2462 13/13 |
| **`filing-watch`**<br>Lists a company's filings with the US regulator for a period. | `REGULATORY_FILING_MONITOR_GENERAL` | [7272](https://devnode.telegraphprotocol.com/api/miners/7272/validation) | approved, 3 of 4 | 0.24 (10) | 16 of 16 cases; adapter 1445 10/10 |
| **`product-code`**<br>Checks the digits of a barcode, book, phone or vehicle number, and looks for recalls. | `PRODUCT_AUTHENTICITY_GENERAL` | [7174](https://devnode.telegraphprotocol.com/api/miners/7174/validation) | inconclusive, 0 asked | 0.24 (10) | 20 of 20 cases; adapter 1049 11/13 |
| **`gas-fee`**<br>Gives the fee on fourteen chains, now or at a past block. | `GAS_PRICE_GENERAL` | [7271](https://devnode.telegraphprotocol.com/api/miners/7271/validation) | approved, 3 of 5 | 0.21 (10) | 17 of 17 cases; adapter 1611 9/11 |
| **`vessel-position`**<br>Reads the newest position report of a ship in the northern Baltic. | `VESSEL_TELEMETRY_VERIFY_GENERAL` | [7427](https://devnode.telegraphprotocol.com/api/miners/7427/validation) | approved, 3 of 3 | 0.20 (10) | 18 of 18 cases; adapter 1103 8/10 |
| **`wash-trading`**<br>Finds the share of volume that only goes round in circles. | `WASH_TRADING_DETECTION_GENERAL` | [7148](https://devnode.telegraphprotocol.com/api/miners/7148/validation) | approved, 3 of 5 | 0.20 (10) | 27 of 27 cases; adapter 981 12/13 |
| **`patch-check`**<br>Reads the recorded test results of a change; it never runs the code. | `CODE_PATCH_VERIFY_GENERAL` | [7144](https://devnode.telegraphprotocol.com/api/miners/7144/validation) | inconclusive, 0 asked | 0.20 (10) | 29 of 29 cases; adapter 2336 16/16 |
| **`depth-slippage`**<br>Adds up both sides of a trading pool in dollars at one block. | `LIQUIDITY_DEPTH_VERIFY_GENERAL` | [7273](https://devnode.telegraphprotocol.com/api/miners/7273/validation) | approved, 3 of 3 | 0.19 (10) | 16 of 16 cases; adapter 2515 11/12 |
| **`ip-location`**<br>Gives the place, network and operator of an address. | `IP_GEOLOCATION_GENERAL` | [7172](https://devnode.telegraphprotocol.com/api/miners/7172/validation) | inconclusive, 0 asked | 0.19 (10) | 11 of 11 cases; adapter 2150 10/10 |
| **`weather`**<br>Sets the forecasts of two or three agencies side by side. | `WEATHER_FORECAST_GENERAL` | [7185](https://devnode.telegraphprotocol.com/api/miners/7185/validation) | approved, 4 of 5 | 0.19 (10) | 22 of 22 cases; adapter 2654 15/15 |
| **`return-window`**<br>Quotes the shop's own policy and works out the last day to return. | `RETURN_POLICY_VERIFY_GENERAL` | [7264](https://devnode.telegraphprotocol.com/api/miners/7264/validation) | inconclusive, 0 asked | 0.16 (10) | 20 of 20 cases; adapter 2376 15/15 |
| **`vendor-check`**<br>Tests the VAT number, the registered name and the sanctions lists. | `VENDOR_VERIFY_GENERAL` | [7180](https://devnode.telegraphprotocol.com/api/miners/7180/validation) | inconclusive, 0 asked | 0.15 (10) | 17 of 17 cases; adapter 1432 11/12 |
| **`po-check`**<br>Holds an order against the record: number, vendor, total, status and limits. | `PURCHASE_ORDER_VERIFY_GENERAL` | [7143](https://devnode.telegraphprotocol.com/api/miners/7143/validation) | approved, 4 of 4 | 0.15 (10) | 19 of 19 cases; adapter 1480 13/14 |
| **`invoice-match`**<br>Compares an invoice with the ledger and the credit notes, and puts a figure on every difference. | `INVOICE_LEDGER_RECONCILE_GENERAL` | [7138](https://devnode.telegraphprotocol.com/api/miners/7138/validation) | approved, 5 of 5 | 0.14 (10) | 42 of 42 cases; adapter 2909 20/22 |
| **`fare-rules`**<br>Reads ticket conditions and the US 24-hour rule, then says what comes back. | `FARE_RULE_VERIFY_GENERAL` | [7177](https://devnode.telegraphprotocol.com/api/miners/7177/validation) | inconclusive, 0 asked | 0.12 (10) | 26 of 26 cases; adapter 2235 16/16 |
| **`company-enrich`**<br>Gives staff numbers with their date, industry and head office. | `B2B_IDENTITY_ENRICHMENT_GENERAL` | [7186](https://devnode.telegraphprotocol.com/api/miners/7186/validation) | inconclusive, 0 asked | 0.11 (10) | 12 of 12 cases; adapter 1804 9/10 |
| **`chain-proof`**<br>Proves an account on each chain against a block hash it recomputes. | `CROSS_CHAIN_STATE_VERIFY_GENERAL` | [7170](https://devnode.telegraphprotocol.com/api/miners/7170/validation) | inconclusive, 0 asked | 0.10 (10) | 15 of 15 cases; adapter 1022 9/10 |
| **`storm-alert`**<br>Scores wind, rain, thunder and US warnings for a place, on a past day or ahead. | `STORM_ALERT_GENERAL` | [7422](https://devnode.telegraphprotocol.com/api/miners/7422/validation) | approved, 4 of 5 | 0.09 (10) | 25 of 25 cases; adapter 2876 14/14 |
| **`bin-stock`**<br>Works out what is on hand, what is free to promise and when to reorder. | `WAREHOUSE_INVENTORY_GENERAL` | [7178](https://devnode.telegraphprotocol.com/api/miners/7178/validation) | inconclusive, 0 asked | 0.01 (10) | 24 of 24 cases; adapter 2226 14/14 |
| **`shipment-delay`**<br>Gives the chance of missing a deadline from the slack and the named risks. | `SHIPMENT_DELAY_RISK_GENERAL` | [7147](https://devnode.telegraphprotocol.com/api/miners/7147/validation) | inconclusive, 0 asked | 0.01 (10) | 18 of 18 cases; adapter 1641 12/13 |
| **`contract-audit`**<br>Tests contract source against known weaknesses, names the lines and the repair. | `SMART_CONTRACT_AUDIT_GENERAL` | [7426](https://devnode.telegraphprotocol.com/api/miners/7426/validation) | approved, 4 of 5 | 0.00 (10) | 25 of 25 cases; adapter 2482 16/16 |
| **`datacenter-pue`**<br>Works out power use and limits from the readings given. | `DATACENTER_TELEMETRY_VERIFY_GENERAL` | [7146](https://devnode.telegraphprotocol.com/api/miners/7146/validation) | refused, 1 of 5 | none | 27 of 27 cases; adapter 1898 9/10 |
| **`malware-hash`**<br>Looks up a file's hash in two malware registries. | `MALWARE_DETECTION_HASH` | [7298](https://devnode.telegraphprotocol.com/api/miners/7298/validation) | approved, 2 of 2 | none | 12 of 12 cases; foundation 10/10 |
| **`onchain-metric`**<br>Reads an account's balance and transaction count at a block. | `ONCHAIN_METRIC_VERIFY_GENERAL` | [7424](https://devnode.telegraphprotocol.com/api/miners/7424/validation) | refused, 1 of 4 | none | 17 of 17 cases; adapter 1012 9/10 |
| **`route-eta`**<br>Gives the distance and driving time between two places. | `ROUTE_ETA_GENERAL` | [7326](https://devnode.telegraphprotocol.com/api/miners/7326/validation) | refused, 1 of 5 | none | 27 of 27 cases; adapter 1102 14/15 |
| **`url-lists`**<br>Looks a link up in six lists and gives the age of its domain. | `URL_SAFE_GENERAL` | [7268](https://devnode.telegraphprotocol.com/api/miners/7268/validation) | refused, 0 of 4 | none | 13 of 13 cases; adapter 1790 10/10 |
<!-- /figures -->

The refused services stay in the table. I do not claim them.

- **Node's test** is the node's own word. "Approved, 3 of 4" means that four answers were graded and three were good enough. The registration number opens the node's record.
- **Node's score** is the mean described above the table. The scores behind each mean are in [`rekod/skor-nod.json`](rekod/skor-nod.json), written by [`skrip/skor_nod.py`](skrip/skor_nod.py).
- **My latest check** counts the test cases with the right result, then the local judge. I run it before a service is registered and again when I change the service, so most of these runs are
  later than the registration. The time of each run is in [`rekod/gerbang/`](rekod/gerbang/). The judge is the network's foundation model, or the adapter that was active for the intent. It scores
  my answer between a good and a bad one, and 8 of 10 cases have to land in the upper half. A service that falls short later, because the node changed its judge, stays in the table with the figure it got. When a service has two or more intents, the check covers the service.
- The same facts as data, with the node's score of each pair: [`rekod/inventori.json`](rekod/inventori.json).

## How an answer is made

No language model runs while a service answers. The serving code (`app.py`, `teras/` and `servis/`) imports no model client. The expected answers of the test cases come from a second path that
does not use the service.

```
 question ──► servis/<service>.py   reads the figures, names and dates it knows how to read
                   │
                   ├─ figures in the question ──► arithmetic in teras/
                   └─ public record           ──► one reading, kept with its address and time
                   ▼
 answer: one sentence that starts with the value · method · evidence · confidence by a fixed rule · limits
```

If a figure or a name is missing, the reply says which one. If a source does not answer, the reply says so instead of guessing. The full contract is
[`docs/SERVICE-CONTRACT.md`](docs/SERVICE-CONTRACT.md), and the choices behind it are in [`docs/02-DECISIONS.md`](docs/02-DECISIONS.md).

Folder names are Malay: *servis* services, *teras* core, *ujian* tests, *ukur* measuring, *rekod* records, *skrip* scripts, *laman* page, *mesej* words. A *gantang* is an old Malay measure for
rice.

## Run it and repeat the tests

You need [uv](https://docs.astral.sh/uv/) and git. No test touches the network: the public records were recorded once, with their address and time.

```sh
bash scripts/gate.sh                                       # everything: more than 6,000 tests and the linter
uv run pytest ujian/test_emas.py -k invoice-match          # one service against its test cases
uv run uvicorn app:app --port 8000                         # the same server on your machine
```

<!-- figures:checks -->
Together the 59 services have 1130 test cases, and at the last check 1130 came out right. Those checks ran between 25 December 2026, 21:47 and 1 January 2027, 17:43 UTC. For 51 services only an adapter judged the wording, not the foundation model.
<!-- /figures -->

The cases are in [`ujian/emas/`](ujian/emas) and the record of each check, with response times, is in [`rekod/gerbang/`](rekod/gerbang). The judge itself is not in this repository. It is
[Telegraph's kit](https://github.com/telegraphprotocol/telegraph-wasm-baseline), and [`ukur/hakim.py`](ukur/hakim.py) shows how it was called.

<!-- figures:blind -->
Separate review sessions, which were given only the public description of each service, wrote 5 new questions for each of 52 services and judged the answers strictly: a right figure in the second sentence counts as wrong. In the first round, on 28 December 2026, 11:53 UTC, 182 of 260 answers were right, and 25 services had fewer than 4 right. I repaired what was wrong, and another session put new questions to the services that had fallen short: 99 of 125 right in round 2 (25), 29 of 40 right in round 3 (8), 8 of 15 right in round 4 (3), 6 of 10 right in round 5 (2), 3 of 5 right in round 6 (1). In brackets is the number of services asked. At least from round 3 on, the sessions had also been shown the titles of my recent commits, so those rounds were not fully blind, and a service that passed late was asked more often than the others. Held to its newest round, 50 of 52 services have at least 4 of 5 right. These do not, and I do not claim them: `malware-hash`, `paper-search`.
<!-- /figures -->

The record is [`rekod/juri-buta.json`](rekod/juri-buta.json): every question, answer, reference and judgement, written by [`skrip/juri_buta.py`](skrip/juri_buta.py).

## Limits

- **English questions only.** The page is in English and Malay; the services read English.
- **A question can be worded in a way that a service does not know.** It should then say what it missed, with a low confidence. Some wordings will still be read wrongly.
- **Some answers depend on a public source being up.** Free sources also limit how often they may be asked.
- **Narrow where the records are narrow.** `travel-disruption` knows airports in the United States and lines in London, not past days. `depth-slippage` reads Uniswap pools on four chains and
  gives their depth, not the slippage of a trade. `delivery-window` has no windows for UPS, DHL and Royal Mail. `sanctions-screen` compares a wallet address only with those that the lists name and follows no payments.
- **Not advice.** A sanctions, severity or fraud result names the list or rule behind it. Someone still has to decide.
- **Test network.** The registrations are on Ethereum Sepolia and the prices are test USDC without value.

<!-- figures:reliability -->
**One server with 2 CPUs.** All services share it, so when that machine is down, every service is down.

A monitor on another machine asks 3 addresses every 5 minutes. From 26 December 2026, 15:05 to 1 January 2027, 21:08 UTC it made 1802 rounds and 1801 were up (99.94%). A round is up when every address answers with HTTP 200 within 8 seconds. 95% of the requests took 0.27 s or less, and the longest time between two rounds was 7 minutes.

The capacity comes from one measurement, on 27 December 2026, 23:28 UTC. Another machine sent 20 requests at the same moment to each of 3 services that compute their answer, one service after the other. Failed or wrong: 1 of 60. For each service 95% of the requests ended within: `invoice-match` 1.02 s, `sla-math` 0.89 s, `test-regression` 1.01 s. The slowest request took 25.00 s. These requests went straight to my server and do not count as use through the network.
<!-- /figures -->

When many connections are opened at the same moment, a few of them are never established, and those requests do not reach the services. I found no cause yet; decision D68 has the figures.
The record is [`rekod/kebolehpercayaan.json`](rekod/kebolehpercayaan.json), written by [`skrip/kebolehpercayaan.py`](skrip/kebolehpercayaan.py).

A copy on your own machine answers most questions. `ip-location`, `sanctions-screen`, `vendor-check` and the British part of `company-register` need data files that are too large for this repository; `skrip/`
has the program that builds each one.

## Sources and licence

Central banks, company registers, vulnerability databases, public blockchain nodes, weather agencies and others: every source stands in [`docs/SOURCES.md`](docs/SOURCES.md) with its address, its
terms in its own words and how the service keeps to them. Sources whose terms did not allow this use are listed there too, and are not read.

The code is under [Apache-2.0](LICENSE). The fonts and the airport list are the work of others, named in [`THIRD_PARTY.md`](THIRD_PARTY.md). The sources keep their own terms.

Contributions are welcome: [`CONTRIBUTING.md`](CONTRIBUTING.md). Report security problems as [`SECURITY.md`](SECURITY.md) says.

## Work with Sasa Teguh

I built this project. I run [Sasa Teguh](https://sasateguh.com), a studio in Malaysia that builds websites found on Google and in AI answers, and sets up systems like this one for businesses.

[Book a call](https://sasateguh.com/book) · hello@sasateguh.com · [More from Sasa Teguh](https://github.com/sasateguh)
