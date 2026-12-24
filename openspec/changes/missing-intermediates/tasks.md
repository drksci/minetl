# Tasks

## 1. What a listed certificate is trusted for

- [x] 1.1 The trust is chosen by the host of each connection, and a listed host's chain must end at a public root.
  Verify: `test_client_certificates.py`, of which the two redirect cases and the root case failed first
- [x] 1.2 D179 widens D70 and records the finding; AGENTS.md and the certificate's header agree with it.
  Verify: read in review

## 2. The hosts

- [ ] 2.1 One request to the Northern Territory host verifies as before. Verify: its status, written here
- [ ] 2.2 Peru's and Morocco's hosts are listed with Sectigo's intermediate, whose SHA-256 is the one in CCADB.
  Verify: a test holds every certificate file to the fingerprint and expiry written beside it
- [ ] 2.3 `pe_ingemmet_geocatmin` is a working entry. Verify: one `check` is `ok`
- [ ] 2.4 `ma_onhym_mining` is configured, or says "no dataset" with the date. Verify: one look, noted in the entry
