# Tasks

## 1. What a listed certificate is trusted for

- [x] 1.1 The trust is chosen by the host of each connection, and a listed host's chain must end at a public root.
  Verify: `test_client_certificates.py`, of which the two redirect cases and the root case failed first
- [x] 1.2 D179 widens D70 and records the finding, and the certificate's header agrees with it.
  Verify: read in review
- [x] 1.3 The Northern Territory host verifies as before. Verify: one request of 2026-12-24 through the live pipeline's
  client was answered 200, once a listed host had the roots of `certifi`

## 2. The hosts

- [x] 2.1 Peru's and Morocco's hosts are listed with Sectigo's intermediate, whose SHA-256 is the one in CCADB.
  Verify: `test_client_certificates.py::test_a_listed_certificate_is_the_one_its_header_describes` holds every
  certificate file to the fingerprint and expiry beside it, and `test_the_hosts_are_the_ones_the_owner_allowed`
- [x] 2.2 `pe_ingemmet_geocatmin` is a working entry. Verify: one `check` on 2026-12-24 was `ok`, a row of each layer
- [x] 2.3 `ma_onhym_mining` is configured. Verify: the map pages of `mining.onhym.com` read two services, so there are
  two entries; one `check` of `ma_onhym_mining` and of `ma_onhym_promotion` on 2026-12-24 was `ok`, a row of each layer
