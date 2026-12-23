# Design

## Context

See proposal.md. `status` already worked out each source's state, and the run history already recorded every attempt.
A run over unchanged inputs must make no commit.

## Goals / Non-Goals

**Goals:** the published table and `status` cannot disagree; time passing alone changes no published byte.

**Non-Goals:** a second place where a state is worked out or written by hand.

## Decisions

- **States are worked out as of the newest row of the run history, not the clock,** and the published reason leaves out
  the try count and the next try time. With the clock, every run would change the table and make a commit.
- **Attempts alone make no commit.** The times and the success rate go out with the next change; a changed state is
  itself a change.
- **One small class for each shared option** (`connectors/ports.py`), and a kind inherits only those it honours. One
  model with every shared field would accept options that do nothing.
- **`catalog_connector` is generated from the registry.** A published build never imports the tests, so a test holds
  `has_contract_test` equal to the kinds the contract suite runs.

## Risks / Trade-offs

- A published health time can lag the last attempt until the next change. `status` has the newest.
- `test_option_names.py` sees only options that reach a request; one used in decoding needs a reader's eye.
