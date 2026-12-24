# Spec Delta

## MODIFIED Requirements

### Requirement: A killed fetch goes on
A run killed at any point SHALL cost, of the pages of a table and the files of a collection, at most those that CocoIndex had not committed: the ones in flight, and one that had just arrived. Those committed before it are not requested again by the next run, for a source whose marker has not changed. Units of an unfinished fetch without a strong marker SHALL be used until 12 hours after the last of them was finished.

#### Scenario: Killed in the fourth page of five
- **WHEN** a run is killed while it fetches the fourth page and is started again
- **THEN** only the fourth and fifth pages are requested

#### Scenario: Killed as a page is committed
- **WHEN** a run is killed after its third page arrived and before CocoIndex committed that page
- **THEN** the next run requests the third page and the later ones, and neither of the first two

#### Scenario: Killed before the commit
- **WHEN** a run is killed after the last page was finished and before the snapshot was written
- **THEN** the next run writes the snapshot and requests no page

#### Scenario: Killed in the first decode
- **WHEN** the first run of a source is killed after its snapshot was written and before its row in the run history
- **THEN** the next run requests no page

#### Scenario: Pages that are too old
- **WHEN** a source has a weak marker and the last page of its unfinished fetch was finished more than 12 hours ago
- **THEN** the next run requests every page

#### Scenario: A fetch longer than twelve hours
- **WHEN** a source has a weak marker, each run fetches some more of its pages, and the first is older than 12 hours
- **THEN** no finished page is requested again, and the fetch ends

#### Scenario: A file without a marker
- **WHEN** a file of a collection has no marker, waits to be committed, and was finished more than 12 hours ago
- **THEN** it is requested again
