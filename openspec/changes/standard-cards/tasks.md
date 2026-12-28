# Tasks

- [x] 1.1 The layout, and the cards of both datasets on it. Verify: `test_cards.py::test_every_card_of_both_datasets_has_the_one_layout`.
- [x] 1.2 A source's card measured from the footers. Verify: `test_publish.py::test_each_source_has_a_card_measured_from_its_tables_and_sent_only_when_it_changed`.
- [x] 1.3 Cards that are left and cards that go. Verify: `test_publish.py::test_the_card_of_a_source_this_machine_lacks_stays_and_one_of_no_source_goes`.
- [x] 1.4 Every published table is named. Verify: `test_publish.py::test_the_card_is_deterministic_and_public_and_publishing_needs_a_token`.
- [x] 1.5 Rendered on a copy of nothing but the real store's footers. Verify: time and size in `MEASUREMENTS.md`.
- [x] 1.6 An audit by an agent that did not write it. Verify: no finding that blocks is open.
- [ ] 1.7 Both datasets published by an ordinary `run`. Verify: an anonymous reader finds a card for each published source and table, and loads by name one that was past the first 20.
