<p align="center"><img src="brand/logo-512.png" width="112" height="112" alt="Gantang"></p>

<h1 align="center">Gantang</h1>

<p align="center"><b>Servis kecil yang mengira jawapannya dan menunjukkan caranya.</b><br>
<a href="https://gantang.aimanmalib.com/ms/">Demo langsung</a> · <a href="#tanya-satu">Tanya satu</a> · <a href="#keputusan-rangkaian">Servis</a> · <a href="#had">Had</a> · <a href="docs/SOURCES.md">Sumber</a> · <a href="README.md">English</a><br>
Dibina di Malaysia oleh <a href="https://aimanmalib.com">Aiman Malib</a> · <a href="https://sasateguh.com">Sasa Teguh</a></p>

<!-- figures:headline -->
59 servis kecil untuk rangkaian Telegraph. Setiap satu mengira jawapannya daripada angka dalam soalan, atau membacanya daripada rekod awam yang dinamakan.

Setiap balasan memberi kaedah dan apa yang tidak diliputi. Balasan yang dibaca daripada rekod turut menamakan sumber dan masa ia dibaca.
<!-- /figures -->

<p align="center"><img src="docs/images/screenshot-desktop.png" width="640" alt="Laman pada desktop: soalan tentang invois, sukatan kayu dengan sebutir padi bagi setiap servis, dan balasan langsung bahawa invois itu sepadan"> <img src="docs/images/screenshot-mobile.png" width="185" alt="Soalan dan balasan yang sama pada telefon"></p>

Penyertaan **Telegraph Season II Hackathon: Part 2**, trek Miners / Providers.

Langsung (Live): https://gantang.aimanmalib.com/ms/ · Adapter penilai: https://github.com/aimanmalib/gantang-penilai

**Juri, dua minit.** 1. Tanya satu servis dengan `curl` di bawah "Tanya satu": tanpa kunci, tanpa dompet. 2. Buka mana-mana pendaftaran dalam jadual di bawah "Keputusan rangkaian" untuk membaca rekod nod sendiri. 3. Tonton: ▶︎ [video demo, 2 min 39 s](https://youtu.be/9ZrYU2tZSmw), dalam bahasa Inggeris, dengan angka 28 Disember 2026. 4. Ulang ujian dengan `bash scripts/gate.sh`.

## Tanya satu

Tanpa kunci dan tanpa dompet. Soalan ditulis dalam bahasa Inggeris:

```sh
curl -sG https://gantang.aimanmalib.com/m/invoice-match --data-urlencode \
  'question=Invoice INV-1042 is for $12,500.00. The ledger shows $12,000.00 posted and a credit memo for $500. Does it reconcile?'
```

Balasannya JSON: jawapan dalam satu ayat, kaedah, bukti dan had. Setiap servis dalam jadual menjawab di `/m/<servis>` dengan cara yang sama, dan [laman](https://gantang.aimanmalib.com/ms/)
menyediakan satu soalan bagi setiap satu. Melalui rangkaian, guna alat `telegraph_ask_miner` pada pelayan MCP Telegraph dan namakan pendaftarannya, contohnya 7138.

## Keputusan rangkaian

<!-- figures:node -->
Pada 1 Januari 2027, 17:45 UTC nod awam melaporkan 59 pendaftaran daripada dompet saya: 55 aktif, 0 menunggu keputusan dan 4 ditolak. Nod menguji setiap servis dengan soalannya sendiri. 37 pasangan servis dan intent lulus. Bagi 22 lagi nod menulis "inconclusive" dengan 0 soalan ditanya, dan 0 masih dalam giliran atau sedang diuji. Servis itu aktif dan boleh dihala, dan jadual memberi semakan saya sendiri bagi setiap satu.
<!-- /figures -->

<!-- figures:scores -->
Selepas ujian itu nod terus bertanya. Dalam setiap epoch, yang berlangsung beberapa jam, ia bertanya satu soalan kepada setiap pasangan dan memberi skor 0 hingga 1. Jadual disusun mengikut purata epoch terbaharu setiap pasangan, paling banyak 10, dengan bilangan epoch dalam kurungan. Epoch tanpa skor ditinggalkan dan tidak dikira 0. Dibaca pada 1 Januari 2027, 21:11 UTC, bagi epoch 293 hingga 329: 57 daripada 59 pasangan servis aktif mempunyai skor, 15 dengan purata 0.5 atau lebih dan 42 di bawahnya. Purata rendah bermaksud nod menilai kebanyakan jawapan itu salah atau belum cukup baik, walaupun semua kes saya sendiri lulus.
<!-- /figures -->

<!-- figures:table -->
| Servis | Intent | Pendaftaran | Ujian nod | Skor nod | Semakan terakhir saya |
|---|---|---|---|---|---|
| **`cve-score`**<br>Mengira semula skor keterukan kelemahan yang diketahui daripada vektornya. | `CVE_LOOKUP_CVSS` | [7181](https://devnode.telegraphprotocol.com/api/miners/7181/validation) | lulus, 2 daripada 2 | 1.00 (10) | 11 daripada 11 kes; model asas 10/10 |
| **`tls-cert`**<br>Menyambung ke laman dan menyemak rantaian sijil, tarikh dan nama. | `SSL_VERIFICATION_CERT` | [7151](https://devnode.telegraphprotocol.com/api/miners/7151/validation) | lulus, 2 daripada 2 | 1.00 (10) | 14 daripada 14 kes; model asas 10/10 |
| **`coin-price`**<br>Membaca harga syiling daripada kontrak suapannya di sebelah senarai pasaran, sekarang atau pada hari lepas. | `CRYPTO_PRICE_USD` | [7755](https://devnode.telegraphprotocol.com/api/miners/7755/validation) | lulus, 1 daripada 1 | 0.99 (10) | 18 daripada 18 kes; model asas 10/10 |
| **`fx-midrate`**<br>Membaca kadar pertengahan pasaran dan membandingkannya dengan bank pusat. | `FX_NOW_EUR`<br>`FX_NOW_CAD`<br>`FX_NOW_SEK`<br>`CURRENCY_EXCHANGE_CONVERT` | [7139](https://devnode.telegraphprotocol.com/api/miners/7139/validation) | lulus, 1 daripada 1<br>lulus, 1 daripada 1<br>lulus, 1 daripada 1<br>lulus, 2 daripada 2 | 0.92 (10)<br>tiada<br>0.92 (10)<br>0.92 (10) | 12 daripada 12 kes; model asas 10/10 |
| **`us-share`**<br>Membaca harga saham AS daripada kontrak suapannya dan menyatakan sama ada pasaran dibuka. | `STOCK_PRICE_US_EQUITY` | [7768](https://devnode.telegraphprotocol.com/api/miners/7768/validation) | lulus, 1 daripada 1 | 0.89 (10) | 15 daripada 15 kes; model asas 10/10 |
| **`air-temp`**<br>Memberi suhu sesuatu tempat sekarang, dengan bacaan stesen terdekat di sebelahnya. | `WEATHER_CHECK_TEMPERATURE` | [7756](https://devnode.telegraphprotocol.com/api/miners/7756/validation) | lulus, 1 daripada 1 | 0.87 (10) | 13 daripada 13 kes; model asas 10/10 |
| **`payment-id`**<br>Menguji nombor kad, IBAN dan nombor bank dengan digit semakannya. | `PAYMENT_METHOD_VERIFY_GENERAL` | [7262](https://devnode.telegraphprotocol.com/api/miners/7262/validation) | inconclusive, 0 ditanya | 0.70 (10) | 16 daripada 16 kes; adapter 1717 11/11 |
| **`token-supply`**<br>Membaca jumlah bekalan pada blok bernombor bersama bahagian yang telah dibakar. | `TOKEN_TOTAL_SUPPLY_VERIFY_GENERAL` | [7149](https://devnode.telegraphprotocol.com/api/miners/7149/validation) | lulus, 5 daripada 5 | 0.63 (10) | 21 daripada 21 kes; adapter 2067 3/11 (di bawah tanda 8 saya) |
| **`document-seal`**<br>Mengira semula cincangan teks atau fail dan menyemak tandatangannya. | `DOCUMENT_AUTHENTICITY_GENERAL` | [7173](https://devnode.telegraphprotocol.com/api/miners/7173/validation) | inconclusive, 0 ditanya | 0.61 (10) | 21 daripada 21 kes; adapter 1528 12/14 |
| **`tx-receipt`**<br>Menyatakan sama ada transaksi berjaya, apa yang dipindahkan dan kosnya. | `ONCHAIN_TX_LOOKUP_GENERAL`<br>`CRYPTO_TRANSFER_VERIFY_GENERAL` | [7266](https://devnode.telegraphprotocol.com/api/miners/7266/validation) | lulus, 3 daripada 4<br>lulus, 2 daripada 3 | 0.73 (10)<br>0.47 (10) | 15 daripada 15 kes; adapter 2910 9/10 |
| **`threat-ip`**<br>Menamakan senarai sekat yang memuatkan alamat dan serangan yang dilaporkan. | `THREAT_IP_REPUTATION_GENERAL` | [7270](https://devnode.telegraphprotocol.com/api/miners/7270/validation) | inconclusive, 0 ditanya | 0.55 (10) | 19 daripada 19 kes; model asas 14/14 |
| **`dns-records`**<br>Bertanya pelayan zon itu sendiri dan dua penyelesai awam, dan menunjukkan sebarang beza. | `DNS_RECORD_LOOKUP_GENERAL` | [7140](https://devnode.telegraphprotocol.com/api/miners/7140/validation) | lulus, 3 daripada 3 | 0.54 (10) | 16 daripada 16 kes; adapter 2863 12/12, adapter 3337 12/12 |
| **`vuln-triage`**<br>Menyusun kelemahan mengikut tertib pembaikan, dengan jadual tetap. | `VULNERABILITY_TRIAGE_GENERAL` | [7182](https://devnode.telegraphprotocol.com/api/miners/7182/validation) | inconclusive, 0 ditanya | 0.50 (10) | 15 daripada 15 kes; adapter 2851 11/12 |
| **`grid-price`**<br>Membaca harga borong elektrik bagi satu zon dan jam. | `GRID_POWER_PRICE_GENERAL` | [7258](https://devnode.telegraphprotocol.com/api/miners/7258/validation) | lulus, 3 daripada 3 | 0.46 (10) | 22 daripada 22 kes; adapter 3285 10/11 |
| **`mail-auth`**<br>Membaca rekod yang menghalang orang lain menghantar e-mel atas nama domain. | `EMAIL_SECURITY_GENERAL` | [7259](https://devnode.telegraphprotocol.com/api/miners/7259/validation) | lulus, 3 daripada 4 | 0.45 (10) | 21 daripada 21 kes; adapter 947 11/11 |
| **`company-register`**<br>Memberi nama sah, nombor, status dan alamat dalam daftar. | `CORPORATE_REGISTRY_LOOKUP_GENERAL` | [7150](https://devnode.telegraphprotocol.com/api/miners/7150/validation) | inconclusive, 0 ditanya | 0.43 (10) | 18 daripada 18 kes; adapter 2519 11/12 |
| **`text-overlap`**<br>Mengukur berapa banyak teks yang sama perkataan demi perkataan dengan teks lain. | `PLAGIARISM_DETECTION_GENERAL` | [7176](https://devnode.telegraphprotocol.com/api/miners/7176/validation) | inconclusive, 0 ditanya | 0.43 (10) | 17 daripada 17 kes; adapter 2524 12/12 |
| **`endpoint-health`**<br>Membuat tiga permintaan bermasa dan melaporkan kod serta masa balas. | `SERVER_UPTIME_MONITOR_GENERAL` | [7269](https://devnode.telegraphprotocol.com/api/miners/7269/validation) | lulus, 5 daripada 5 | 0.42 (10) | 19 daripada 19 kes; adapter 2520 12/12 |
| **`validator-duty`**<br>Membaca status, baki dan denda pengesah Ethereum. | `VALIDATOR_PERFORMANCE_VERIFY_GENERAL` | [7171](https://devnode.telegraphprotocol.com/api/miners/7171/validation) | lulus, 3 daripada 3 | 0.42 (10) | 13 daripada 13 kes; adapter 2501 10/10 |
| **`travel-disruption`**<br>Membaca henti darat di lapangan terbang AS dan status laluan London. | `TRAVEL_DISRUPTION_GENERAL` | [7265](https://devnode.telegraphprotocol.com/api/miners/7265/validation) | inconclusive, 0 ditanya | 0.42 (10) | 26 daripada 26 kes; adapter 1729 14/16 |
| **`macro-print`**<br>Memberi angka sesebuah negara bagi satu tahun, bersama tarikh ia diterbitkan. | `MACRO_ECONOMIC_INDICATOR_GENERAL` | [7179](https://devnode.telegraphprotocol.com/api/miners/7179/validation) | lulus, 3 daripada 4 | 0.41 (10) | 19 daripada 19 kes; adapter 3136 14/14 |
| **`hashprice`**<br>Mengira pendapatan seunit kuasa perlombongan pada blok tertentu. | `MINING_HASHPRICE_VERIFY_GENERAL` | [7260](https://devnode.telegraphprotocol.com/api/miners/7260/validation) | lulus, 3 daripada 3 | 0.41 (10) | 15 daripada 15 kes; adapter 2411 7/11 (di bawah tanda 8 saya) |
| **`sanctions-screen`**<br>Membandingkan nama dengan senarai AS, EU, UK dan PBB. | `SANCTIONS_SCREENING_MATCH_GENERAL` | [7169](https://devnode.telegraphprotocol.com/api/miners/7169/validation) | inconclusive, 0 ditanya | 0.39 (10) | 23 daripada 23 kes; adapter 2417 14/14 |
| **`test-regression`**<br>Membandingkan dua larian ujian demi ujian dan menamakan yang rosak. | `REGRESSION_VERIFY_GENERAL` | [7145](https://devnode.telegraphprotocol.com/api/miners/7145/validation) | inconclusive, 0 ditanya | 0.37 (10) | 20 daripada 20 kes; adapter 3056 11/12 |
| **`port-congestion`**<br>Membandingkan singgahan kapal minggu ini dengan setahun dan menganggar masa menunggu. | `LIVE_PORT_CONGESTION_GENERAL` | [7971](https://devnode.telegraphprotocol.com/api/miners/7971/validation) | lulus, 4 daripada 5 | 0.36 (1) | 18 daripada 18 kes; adapter 3014 13/14 |
| **`dependency-cve`**<br>Mencari kelemahan yang diketahui bagi satu versi pakej dan versi yang membaikinya. | `SECURITY_REVIEW_GENERAL` | [7184](https://devnode.telegraphprotocol.com/api/miners/7184/validation) | inconclusive, 0 ditanya | 0.34 (10) | 17 daripada 17 kes; adapter 2860 14/14 |
| **`paper-search`**<br>Menggabungkan tiga indeks kertas kajian dan membuang pendua. | `ACADEMIC_SEARCH_GENERAL` | [7183](https://devnode.telegraphprotocol.com/api/miners/7183/validation) | inconclusive, 0 ditanya | 0.32 (10) | 12 daripada 12 kes; adapter 1197 9/10 |
| **`wallet-balance`**<br>Menyelesaikan nama dan membaca baki pada blok bernombor. | `WALLET_BALANCE_CHECK_GENERAL` | [7261](https://devnode.telegraphprotocol.com/api/miners/7261/validation) | lulus, 5 daripada 5 | 0.31 (10) | 21 daripada 21 kes; adapter 965 9/10 |
| **`delivery-window`**<br>Membaca tempoh penghantaran yang diterbitkan syarikat penghantar dan mengira harinya. | `DELIVERY_WINDOW_VERIFY_GENERAL` | [7257](https://devnode.telegraphprotocol.com/api/miners/7257/validation) | inconclusive, 0 ditanya | 0.30 (5) | 15 daripada 15 kes; adapter 1873 8/10 |
| **`tx-risk`**<br>Menjumlahkan tanda amaran bernama pada satu transaksi kepada satu skor. | `TRANSACTION_RISK_GENERAL` | [7425](https://devnode.telegraphprotocol.com/api/miners/7425/validation) | lulus, 3 daripada 3 | 0.29 (10) | 18 daripada 18 kes; adapter 2610 10/10 |
| **`reserve-ratio`**<br>Membaca rizab yang diakui bagi sesuatu aset dan membandingkannya dengan bekalan. | `ASSET_RESERVE_ATTESTATION_GENERAL` | [7256](https://devnode.telegraphprotocol.com/api/miners/7256/validation) | lulus, 4 daripada 5 | 0.29 (10) | 26 daripada 26 kes; adapter 1446 14/14 |
| **`defi-yield`**<br>Memisahkan hasil kolam kepada asas dan ganjaran, bersama saiznya. | `CRYPTO_YIELD_RATE_GENERAL` | [7175](https://devnode.telegraphprotocol.com/api/miners/7175/validation) | lulus, 3 daripada 4 | 0.28 (10) | 18 daripada 18 kes; adapter 2885 10/11 |
| **`sla-math`**<br>Mengira masa hidup, masa henti yang dibenarkan dan minit yang melebihinya. | `SLA_COMPLIANCE_GENERAL` | [7263](https://devnode.telegraphprotocol.com/api/miners/7263/validation) | lulus, 3 daripada 5 | 0.27 (10) | 31 daripada 31 kes; adapter 2889 18/18 |
| **`tvl`**<br>Memberi nilai yang dipegang protokol, rantaian atau kolam, hari ini atau pada hari lampau. | `TVL_LOOKUP_GENERAL` | [7267](https://devnode.telegraphprotocol.com/api/miners/7267/validation) | lulus, 4 daripada 5 | 0.26 (10) | 20 daripada 20 kes; adapter 2462 13/13 |
| **`filing-watch`**<br>Menyenaraikan penyata syarikat kepada pengawal selia AS bagi satu tempoh. | `REGULATORY_FILING_MONITOR_GENERAL` | [7272](https://devnode.telegraphprotocol.com/api/miners/7272/validation) | lulus, 3 daripada 4 | 0.24 (10) | 16 daripada 16 kes; adapter 1445 10/10 |
| **`product-code`**<br>Menyemak digit kod bar, nombor buku, telefon atau kenderaan, dan mencari notis panggil balik. | `PRODUCT_AUTHENTICITY_GENERAL` | [7174](https://devnode.telegraphprotocol.com/api/miners/7174/validation) | inconclusive, 0 ditanya | 0.24 (10) | 20 daripada 20 kes; adapter 1049 11/13 |
| **`gas-fee`**<br>Memberi yuran pada empat belas rantaian, sekarang atau pada blok lampau. | `GAS_PRICE_GENERAL` | [7271](https://devnode.telegraphprotocol.com/api/miners/7271/validation) | lulus, 3 daripada 5 | 0.21 (10) | 17 daripada 17 kes; adapter 1611 9/11 |
| **`vessel-position`**<br>Membaca laporan kedudukan terbaharu kapal di utara Laut Baltik. | `VESSEL_TELEMETRY_VERIFY_GENERAL` | [7427](https://devnode.telegraphprotocol.com/api/miners/7427/validation) | lulus, 3 daripada 3 | 0.20 (10) | 18 daripada 18 kes; adapter 1103 8/10 |
| **`wash-trading`**<br>Mencari bahagian dagangan yang hanya berpusing antara pihak yang sama. | `WASH_TRADING_DETECTION_GENERAL` | [7148](https://devnode.telegraphprotocol.com/api/miners/7148/validation) | lulus, 3 daripada 5 | 0.20 (10) | 27 daripada 27 kes; adapter 981 12/13 |
| **`patch-check`**<br>Membaca keputusan ujian yang direkod bagi satu perubahan; kod tidak pernah dijalankan. | `CODE_PATCH_VERIFY_GENERAL` | [7144](https://devnode.telegraphprotocol.com/api/miners/7144/validation) | inconclusive, 0 ditanya | 0.20 (10) | 29 daripada 29 kes; adapter 2336 16/16 |
| **`depth-slippage`**<br>Menjumlahkan kedua-dua belah kolam dagangan dalam dolar pada satu blok. | `LIQUIDITY_DEPTH_VERIFY_GENERAL` | [7273](https://devnode.telegraphprotocol.com/api/miners/7273/validation) | lulus, 3 daripada 3 | 0.19 (10) | 16 daripada 16 kes; adapter 2515 11/12 |
| **`ip-location`**<br>Memberi tempat, rangkaian dan pengendali sesuatu alamat. | `IP_GEOLOCATION_GENERAL` | [7172](https://devnode.telegraphprotocol.com/api/miners/7172/validation) | inconclusive, 0 ditanya | 0.19 (10) | 11 daripada 11 kes; adapter 2150 10/10 |
| **`weather`**<br>Meletakkan ramalan dua atau tiga agensi sebelah-menyebelah. | `WEATHER_FORECAST_GENERAL` | [7185](https://devnode.telegraphprotocol.com/api/miners/7185/validation) | lulus, 4 daripada 5 | 0.19 (10) | 22 daripada 22 kes; adapter 2654 15/15 |
| **`return-window`**<br>Memetik polisi kedai itu sendiri dan mengira hari terakhir untuk memulangkan barang. | `RETURN_POLICY_VERIFY_GENERAL` | [7264](https://devnode.telegraphprotocol.com/api/miners/7264/validation) | inconclusive, 0 ditanya | 0.16 (10) | 20 daripada 20 kes; adapter 2376 15/15 |
| **`vendor-check`**<br>Menguji nombor VAT, nama berdaftar dan senarai sekatan. | `VENDOR_VERIFY_GENERAL` | [7180](https://devnode.telegraphprotocol.com/api/miners/7180/validation) | inconclusive, 0 ditanya | 0.15 (10) | 17 daripada 17 kes; adapter 1432 11/12 |
| **`po-check`**<br>Menyemak pesanan dengan rekod: nombor, pembekal, jumlah, status dan had. | `PURCHASE_ORDER_VERIFY_GENERAL` | [7143](https://devnode.telegraphprotocol.com/api/miners/7143/validation) | lulus, 4 daripada 4 | 0.15 (10) | 19 daripada 19 kes; adapter 1480 13/14 |
| **`invoice-match`**<br>Membandingkan invois dengan lejar dan nota kredit, dan memberi angka bagi setiap beza. | `INVOICE_LEDGER_RECONCILE_GENERAL` | [7138](https://devnode.telegraphprotocol.com/api/miners/7138/validation) | lulus, 5 daripada 5 | 0.14 (10) | 42 daripada 42 kes; adapter 2909 20/22 |
| **`fare-rules`**<br>Membaca syarat tiket dan peraturan 24 jam AS, kemudian menyatakan jumlah yang dipulangkan. | `FARE_RULE_VERIFY_GENERAL` | [7177](https://devnode.telegraphprotocol.com/api/miners/7177/validation) | inconclusive, 0 ditanya | 0.12 (10) | 26 daripada 26 kes; adapter 2235 16/16 |
| **`company-enrich`**<br>Memberi bilangan pekerja bersama tarikhnya, industri dan ibu pejabat. | `B2B_IDENTITY_ENRICHMENT_GENERAL` | [7186](https://devnode.telegraphprotocol.com/api/miners/7186/validation) | inconclusive, 0 ditanya | 0.11 (10) | 12 daripada 12 kes; adapter 1804 9/10 |
| **`chain-proof`**<br>Membuktikan akaun pada setiap rantaian dengan cincangan blok yang dikira semula. | `CROSS_CHAIN_STATE_VERIFY_GENERAL` | [7170](https://devnode.telegraphprotocol.com/api/miners/7170/validation) | inconclusive, 0 ditanya | 0.10 (10) | 15 daripada 15 kes; adapter 1022 9/10 |
| **`storm-alert`**<br>Memberi skor angin, hujan, guruh dan amaran AS bagi satu tempat, pada hari lalu atau akan datang. | `STORM_ALERT_GENERAL` | [7422](https://devnode.telegraphprotocol.com/api/miners/7422/validation) | lulus, 4 daripada 5 | 0.09 (10) | 25 daripada 25 kes; adapter 2876 14/14 |
| **`bin-stock`**<br>Mengira stok yang ada, baki yang boleh dijanjikan dan masa untuk memesan semula. | `WAREHOUSE_INVENTORY_GENERAL` | [7178](https://devnode.telegraphprotocol.com/api/miners/7178/validation) | inconclusive, 0 ditanya | 0.01 (10) | 24 daripada 24 kes; adapter 2226 14/14 |
| **`shipment-delay`**<br>Memberi peluang terlepas tarikh akhir daripada masa lebihan dan risiko yang dinamakan. | `SHIPMENT_DELAY_RISK_GENERAL` | [7147](https://devnode.telegraphprotocol.com/api/miners/7147/validation) | inconclusive, 0 ditanya | 0.01 (10) | 18 daripada 18 kes; adapter 1641 12/13 |
| **`contract-audit`**<br>Menguji kod sumber kontrak terhadap kelemahan yang diketahui, menamakan baris dan pembaikannya. | `SMART_CONTRACT_AUDIT_GENERAL` | [7426](https://devnode.telegraphprotocol.com/api/miners/7426/validation) | lulus, 4 daripada 5 | 0.00 (10) | 25 daripada 25 kes; adapter 2482 16/16 |
| **`datacenter-pue`**<br>Mengira penggunaan kuasa dan had daripada bacaan yang diberi. | `DATACENTER_TELEMETRY_VERIFY_GENERAL` | [7146](https://devnode.telegraphprotocol.com/api/miners/7146/validation) | ditolak, 1 daripada 5 | tiada | 27 daripada 27 kes; adapter 1898 9/10 |
| **`malware-hash`**<br>Mencari cincangan fail dalam dua daftar perisian hasad. | `MALWARE_DETECTION_HASH` | [7298](https://devnode.telegraphprotocol.com/api/miners/7298/validation) | lulus, 2 daripada 2 | tiada | 12 daripada 12 kes; model asas 10/10 |
| **`onchain-metric`**<br>Membaca baki dan bilangan transaksi akaun pada satu blok. | `ONCHAIN_METRIC_VERIFY_GENERAL` | [7424](https://devnode.telegraphprotocol.com/api/miners/7424/validation) | ditolak, 1 daripada 4 | tiada | 17 daripada 17 kes; adapter 1012 9/10 |
| **`route-eta`**<br>Memberi jarak dan masa memandu antara dua tempat. | `ROUTE_ETA_GENERAL` | [7326](https://devnode.telegraphprotocol.com/api/miners/7326/validation) | ditolak, 1 daripada 5 | tiada | 27 daripada 27 kes; adapter 1102 14/15 |
| **`url-lists`**<br>Mencari pautan dalam enam senarai dan memberi umur domainnya. | `URL_SAFE_GENERAL` | [7268](https://devnode.telegraphprotocol.com/api/miners/7268/validation) | ditolak, 0 daripada 4 | tiada | 13 daripada 13 kes; adapter 1790 10/10 |
<!-- /figures -->

Servis yang ditolak kekal dalam jadual. Saya tidak menuntutnya.

- **Ujian nod** ialah kata nod sendiri. "Lulus, 3 daripada 4" bermaksud empat jawapan dinilai dan tiga cukup baik. Nombor pendaftaran membuka rekod nod.
- **Skor nod** ialah purata yang diterangkan di atas jadual. Skor di sebalik setiap purata ada dalam [`rekod/skor-nod.json`](rekod/skor-nod.json), ditulis oleh [`skrip/skor_nod.py`](skrip/skor_nod.py).
- **Semakan terakhir saya** mengira kes ujian yang hasilnya betul, kemudian hakim tempatan. Saya menjalankannya sebelum servis didaftarkan dan sekali lagi apabila servis diubah, jadi kebanyakan
  larian ini lebih lewat daripada pendaftaran. Masa setiap larian ada dalam [`rekod/gerbang/`](rekod/gerbang/). Hakim itu model asas rangkaian, atau adapter
  yang aktif bagi intent itu. Ia menilai jawapan saya di antara satu jawapan baik dan satu jawapan buruk, dan 8 daripada 10 kes mesti jatuh di separuh atas. Servis yang kemudian tidak mencapainya kerana nod menukar hakimnya kekal dalam jadual dengan angka yang diperolehnya.
- Fakta yang sama sebagai data: [`rekod/inventori.json`](rekod/inventori.json).

## Cara jawapan dibuat

Tiada model bahasa berjalan semasa servis menjawab. Kod pelayan (`app.py`, `teras/` dan `servis/`) tidak mengimport klien model. Jawapan jangkaan bagi kes ujian datang daripada laluan kedua yang
tidak memakai servis itu. Jika angka atau nama tiada, balasan menyebut yang mana. Jika sumber tidak menjawab, balasan mengatakannya dan tidak meneka.

## Jalankan dan ulang ujian

Anda perlukan [uv](https://docs.astral.sh/uv/) dan git. Tiada ujian menyentuh rangkaian.

```sh
bash scripts/gate.sh                                       # semuanya: lebih 6,000 ujian dan pemeriksa gaya kod
uv run pytest ujian/test_emas.py -k invoice-match          # satu servis dengan kes ujiannya
uv run uvicorn app:app --port 8000                         # pelayan yang sama pada mesin anda
```

<!-- figures:checks -->
Kesemua 59 servis mempunyai 1130 kes ujian, dan pada semakan terakhir 1130 betul. Semakan itu berjalan antara 25 Disember 2026, 21:47 dan 1 Januari 2027, 17:43 UTC. Bagi 51 servis hanya adapter yang menilai ayat jawapan, bukan model asas.
<!-- /figures -->

<!-- figures:blind -->
Sesi semakan berasingan, yang hanya diberi penerangan awam setiap servis, menulis 5 soalan baharu bagi setiap satu daripada 52 servis dan menilai jawapannya dengan ketat: angka betul dalam ayat kedua dikira salah. Dalam pusingan pertama, pada 28 Disember 2026, 11:53 UTC, 182 daripada 260 jawapan betul, dan 25 servis mendapat kurang daripada 4 betul. Saya baiki apa yang salah, dan sesi lain menulis soalan baharu bagi servis yang belum cukup: 99 daripada 125 betul dalam pusingan 2 (25), 29 daripada 40 betul dalam pusingan 3 (8), 8 daripada 15 betul dalam pusingan 4 (3), 6 daripada 10 betul dalam pusingan 5 (2), 3 daripada 5 betul dalam pusingan 6 (1). Dalam kurungan ialah bilangan servis yang disoal. Sekurang-kurangnya mulai pusingan 3, sesi itu turut dipaparkan tajuk komit terbaharu saya, jadi pusingan itu tidak buta sepenuhnya, dan servis yang lulus lewat disoal lebih kerap daripada yang lain. Mengikut pusingan terbaharunya, 50 daripada 52 servis mendapat sekurang-kurangnya 4 daripada 5 betul. Yang belum, dan tidak saya tuntut: `malware-hash`, `paper-search`.
<!-- /figures -->

Rekodnya ialah [`rekod/juri-buta.json`](rekod/juri-buta.json): setiap soalan, jawapan, rujukan dan penilaian, ditulis oleh [`skrip/juri_buta.py`](skrip/juri_buta.py).

## Had

- **Soalan bahasa Inggeris sahaja.** Laman ada dalam bahasa Inggeris dan Melayu; servis membaca bahasa Inggeris.
- **Soalan boleh ditulis dengan cara yang servis tidak kenal.** Ia sepatutnya menyebut apa yang terlepas, dengan keyakinan rendah. Sesetengah ayat masih akan disalah baca.
- **Sesetengah jawapan bergantung pada sumber awam** yang mesti hidup dan yang mengehadkan bilangan bacaan.
- **Bukan nasihat.** Hasil tentang sekatan, keterukan atau penipuan menamakan senarai atau peraturan di belakangnya. Manusia masih perlu membuat keputusan.
- **Rangkaian ujian.** Pendaftaran di Ethereum Sepolia dan harganya USDC ujian tanpa nilai.

<!-- figures:reliability -->
**Satu pelayan dengan 2 CPU.** Semua servis berkongsi pelayan itu, jadi jika ia mati, semua servis mati.

Pemantau pada mesin lain bertanya 3 alamat setiap 5 minit. Dari 26 Disember 2026, 15:05 hingga 1 Januari 2027, 21:08 UTC ia membuat 1802 pusingan dan 1801 berjaya (99.94%). Satu pusingan berjaya apabila setiap alamat menjawab dengan HTTP 200 dalam 8 saat. 95% daripada permintaan mengambil 0.27 s atau kurang, dan jarak paling lama antara dua pusingan ialah 7 minit.

Kapasiti datang daripada satu ukuran, pada 27 Disember 2026, 23:28 UTC. Mesin lain menghantar 20 permintaan serentak kepada setiap satu daripada 3 servis yang mengira jawapannya, satu servis selepas yang lain. Gagal atau salah: 1 daripada 60. Bagi setiap servis, 95% daripada permintaan tamat dalam: `invoice-match` 1.02 s, `sla-math` 0.89 s, `test-regression` 1.01 s. Permintaan paling lambat mengambil 25.00 s. Permintaan ini terus ke pelayan saya dan tidak dikira sebagai penggunaan melalui rangkaian.
<!-- /figures -->

Apabila banyak sambungan dibuka serentak, beberapa daripadanya tidak terbentuk, dan permintaan itu tidak sampai kepada servis. Puncanya belum saya temui; keputusan D68 memberi angkanya.
Rekodnya [`rekod/kebolehpercayaan.json`](rekod/kebolehpercayaan.json), ditulis oleh [`skrip/kebolehpercayaan.py`](skrip/kebolehpercayaan.py).

## Sumber dan lesen

Setiap sumber ada dalam [`docs/SOURCES.md`](docs/SOURCES.md) bersama alamat, syaratnya dan cara servis mematuhinya. Kod di bawah [Apache-2.0](LICENSE). Kerja orang lain dinamakan dalam
[`THIRD_PARTY.md`](THIRD_PARTY.md).
