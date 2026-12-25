# Sources and their terms

What each source allows, in its own words, and what we do about it. A source is listed here before a service that reads it is registered; `ukur/gerbang.py` checks
that the key in `config/sumber.yaml` and every address behind it are named. All pages were read on 25 December 2026. The quotes are short extracts, not the full terms.

`invoice-match`, `po-check`, `patch-check`, `test-regression` and `datacenter-pue` read no source: they work on what the question states. `wash-trading` reads
none either when the question lists the trades.

## Read by a service

| Key | Publisher and address | Terms | What they say | How we keep to it |
|---|---|---|---|---|
| `ecb` | European Central Bank, `www.ecb.europa.eu` | [Disclaimer and copyright](https://www.ecb.europa.eu/services/using-our-site/disclaimer/html/index.en.html) | "users of this website may make free use of the information obtained directly from it", with the ECB "cited as the source" and any modification "stated explicitly" | Named in `evidence` with its date. A cross rate is described as computed in `method` |
| `riksbank` | Sveriges Riksbank, `api.riksbank.se` | [API page](https://www.riksbank.se/en-gb/statistics/interest-rates-and-exchange-rates/retrieving-interest-rates-and-exchange-rates-via-api/) | "You can use the API free of charge." The number of calls per address is limited, and the rates "should therefore not be used for transactional purposes" | Read at most once an hour, for SEK only. Every answer says it is a mid-market reference, not a price |
| `bank-of-canada` | Bank of Canada, `www.bankofcanada.ca` | [Terms of use](https://www.bankofcanada.ca/terms/) | "the Bank permits you to freely use, copy, distribute and transmit its website content"; "You must attribute the Bank of Canada as the source" and "indicate if changes were made" | Named in `evidence` with its date; read at most twice an hour |
| `ethereum` | PublicNode, `ethereum-rpc.publicnode.com`; when it does not answer, dRPC, `eth.drpc.org` | [PublicNode](https://www.publicnode.com/terms), [dRPC](https://drpc.org/terms-of-use) | PublicNode: "You may access the Endpoints by automated means, including scripts, bots, indexers and AI agents"; "You may use it in your own applications and services, including displaying it to your users, but you may not resell access to the Endpoints or such data as a standalone product". dRPC: a right "to access and use the Services"; its public nodes are free with rate limits | A service returns a figure it computed, never a raw RPC reply. One reading serves every question for 60 s |
| `polygon` | PublicNode, `polygon-bor-rpc.publicnode.com`; then dRPC, `polygon.drpc.org` | As above | As above | As above |
| `base` | PublicNode, `base-rpc.publicnode.com`; then dRPC, `base.drpc.org` | As above | As above | As above. `token-supply` and `wash-trading` read token contracts and Uniswap Swap events here |
| `arbitrum` | PublicNode, `arbitrum-one-rpc.publicnode.com`; then dRPC, `arbitrum.drpc.org` | As above | As above | As above |
| `gleif` | Global Legal Entity Identifier Foundation, `api.gleif.org` | [LEI data terms of use](https://www.gleif.org/en/meta/lei-data-terms-of-use) | "The Access Service on the website http(s)://www.gleif.org is provided for free. The data available through the Access Service are provided under the CC0 licence" | `company-register` asks for one LEI, one registry number or one name per question (at most 20 rows) and keeps each reply for an hour. GLEIF and the LEI are named in `evidence` |
| Companies House summary (a file, no key) | Companies House, Free Company Data Product, `download.companieshouse.gov.uk` | [Data products](https://www.gov.uk/guidance/companies-house-data-products), [download page](https://download.companieshouse.gov.uk/en_output.html) | "We impose no rules or requirements on how the information on the public register is used, and we're not responsible for your use of the company data." The user is "responsible for complying with any applicable data protection, copyright and other legislation". The snapshot is "provided free of charge and will not be supported" | One download of the snapshot of 24 December 2026, turned into a summary by `skrip/ch_sqlite.py` (number, name, status, incorporation date, registered address; no officers or owners) and mounted read only. The register and the snapshot date are named in `evidence` and in the answer |
| `doh-cloudflare` | Cloudflare 1.1.1.1, `cloudflare-dns.com` | [Terms of use](https://developers.cloudflare.com/1.1.1.1/terms-of-use/), [online services](https://www.cloudflare.com/website-terms/) | The resolver is among the services "publicly available without a subscription or a Cloudflare account"; one "may not exceed or circumvent" its limits or "overburden" it | One question per name and type, kept for 30 s |
| `doh-google` | Google Public DNS, `dns.google` | [Terms](https://developers.google.com/speed/public-dns/terms), [Google APIs terms](https://developers.google.com/terms) | No "cached copies longer than permitted by the cache header"; content is not redistributed "unless expressly permitted by the content owner"; no client that "functions substantially the same as the APIs" | See the note below |
| `portwatch-ports` | International Monetary Fund, IMF PortWatch port database, `services9.arcgis.com` (ArcGIS Online for the IMF) | [IMF Copyright and Usage](https://www.imf.org/en/about/copyright-and-terms); dataset citation on [PortWatch](https://portwatch.imf.org/pages/data-and-methodology) | Under the special terms for statistical data, users "may download, extract, copy, create derivative works, publish, distribute, and use Data" with "attribution to the IMF as the source"; a material transformation "must be stated explicitly". The IMF "prohibits bulk download of information by automated technology without explicit permission". Recommended citation: "Sources: UN Global Platform; IMF PortWatch (portwatch.imf.org)." | `shipment-delay` asks for one port by name per question (at most two ports), never the whole table, and keeps each reply for a day. `evidence` names IMF PortWatch; `method` says the delay probability is our own model |
| `portwatch-disruptions` | IMF PortWatch disruption events by port, `services9.arcgis.com` | As above | As above | One query per port found, kept for an hour. On 25 December 2026 the newest event in this layer was dated 14 August 2026, so most answers will say no event was found |
| `open-meteo` | Open-Meteo, `api.open-meteo.com` | [Terms](https://open-meteo.com/en/terms) | The free API is for "non-commercial purposes", with "Less than 10'000 API calls per day, 5'000 per hour and 600 per minute", and "You accept to the CC-BY 4.0 licence" | One daily gust forecast per destination port and question, kept for an hour; non-commercial entry. Named in `evidence` with the time it was read |

**Chainlink price feeds** are contracts on Ethereum and Polygon, read through the two RPC sources above. The [terms](https://chain.link/terms) grant a licence to use the services "in
accordance with their intended uses and using their designated public interfaces", and forbid extracting data by means "not provided by us". The
[documentation](https://docs.chain.link/data-feeds/using-data-feeds) describes reading a feed off chain with a Web3 package through any RPC endpoint; `teras/kadar.py` calls the same function,
`latestRoundData()`. No Chainlink website or API is read. The feed, its contract and the time of its round are named in `evidence`.

**Google Public DNS.** Our reading of these terms: DNS records are published by the owner of the zone for anyone to look up, so the owner permits showing them. `dns-records` is not another
resolver: its answer comes from the zone's own name servers, and Google is one of two parties it is compared with. Replies from Google are not kept at all (`cache_s: 0`).

**Direct TLS handshakes** (`tls-cert`) go to the host named in the question, port 443 only, after every address of the host is checked to be public
(`teras/pagar.py`). There are no terms to accept; one result per host is kept for five minutes. The certificate is checked against the Mozilla root store
shipped in `certifi` (MPL-2.0). A certificate that passes is looked up in the revocation list (CRL) whose address it carries, published by its issuer for
anyone to read; the address goes through the same guard (public addresses, ports 80 and 443, at most 1 MB) and each list is kept for an hour.

**Authoritative name servers** (`dns-records`) are asked directly, at most two per question, over the public DNS protocol. There are no terms to accept. Addresses that are not public are refused.

## Read only to check our own answers

| Publisher and address | Terms | Used for |
|---|---|---|
| Norges Bank, `data.norges-bank.no` | [Copyright and liability](https://www.norges-bank.no/en/disclaimer/): copies "may be made of material on this website, provided that Norges Bank is quoted as the source" | The reference of `ukur/rujukan.py` for the exchange-rate intents, because no service reads it. The rates go through the Norwegian krone, so they are computed by us |
| Google Public DNS over plain DNS, `8.8.8.8` | As above | The second path of the `dns-records` golden cases (`skrip/rakam.py`), run by hand when cases are recorded |

## Not used

- 1RPC was a second fallback for the two chains. Its free plan is 200 requests a day and it answered every request from our host with "You've reached the usage limit", so it was removed.
- The free feed of OpenPhish, ERCOT and beaconcha.in: see `docs/SERVICE-CONTRACT.md`.
- SEC EDGAR (`data.sec.gov`, `www.sec.gov`). Its fair access policy asks automated clients to declare a company name and a contact e-mail in the User-Agent; this
  project sends `gantang/0.1` and nothing more, and `www.sec.gov` answers that with 403. GLEIF covers US companies that hold an LEI (decision D27).
