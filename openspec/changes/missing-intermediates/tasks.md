# Tasks

## 1. What a listed certificate is trusted for

- [x] 1.1 The trust is chosen by the host of each connection, and a listed host's chain must end at a public root.
  Verify: `test_client_certificates.py`, of which the two redirect cases and the root case failed first
- [x] 1.2 D179 widens D70 and records the finding, and the certificate's header agrees with it.
  Verify: read in review
- [x] 1.3 The Northern Territory host verifies as before. Verify: one request of 2026-12-24 through the live pipeline's
  client was answered 200, once a listed host had the roots of `certifi`

## 2. The hosts

- [ ] 2.1 Peru's and Morocco's hosts are listed with Sectigo's intermediate, whose SHA-256 is the one in CCADB.
  Verify: a test holds every certificate file to the fingerprint and expiry written beside it
- [ ] 2.2 `pe_ingemmet_geocatmin` is a working entry. Verify: one `check` is `ok`
- [ ] 2.3 `ma_onhym_mining` is configured, or says "no dataset" with the date. Verify: one look, noted in the entry
- [ ] 2.4 AGENTS.md names D179 in place of D70. Verify: the owner makes or approves the edit
