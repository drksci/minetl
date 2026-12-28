## ADDED Requirements

### Requirement: A changed licence text is held
A whole fetch SHALL be held when the publisher's own answers state a licence text that says something the texts last heard of the source did not. Its last snapshot SHALL stay published until a person runs `run --accept <source>`, which takes what comes and records the new text. `status` SHALL quote both texts. White space, capitals, dates, times and the years of a copyright notice SHALL NOT count, and no request SHALL be made for the text.

#### Scenario: The terms change
- **WHEN** an ArcGIS layer's `copyrightText` changes from one licence to another
- **THEN** the source is `held`, what is published stays as it was, and `status` shows both texts and `run --accept <source>`

#### Scenario: The data did not change
- **WHEN** the change marker is the one of the last fetch and the licence text is another
- **THEN** the source is held, and no page is asked for

#### Scenario: A text is heard for the first time
- **WHEN** a publisher's answers state a licence text and none is recorded for the source
- **THEN** the text is recorded and nothing is held

#### Scenario: Accepted
- **WHEN** `run --accept <source>` was run on a held licence text and the same text is served at the next run
- **THEN** the source is not held

#### Scenario: A new year or day
- **WHEN** a copyright notice differs from the last only in its year, or a text only in a date or a time
- **THEN** nothing is held

#### Scenario: Terms named by a year
- **WHEN** "Terms 2019" becomes "Terms 2024"
- **THEN** the source is held

#### Scenario: A text that is gone
- **WHEN** a publisher's answers no longer state a licence, and later state another than the last one heard
- **THEN** the first holds nothing and the second is held

#### Scenario: No text to watch
- **WHEN** a publisher's answers state no licence
- **THEN** none is recorded, no request is added and nothing is held

#### Scenario: The publisher's words stay here
- **WHEN** a source is held for its licence text and the facets are published
- **THEN** no published file has the new text

### Requirement: A first licence text that may forbid something is shown
When a publisher's answers state a licence text for the first time and it has the words of a restriction, `status` SHALL quote it for 30 days and SHALL hold nothing.

#### Scenario: All rights reserved
- **WHEN** a source with no recorded licence text states "All rights reserved"
- **THEN** its new data is published, and `status` has a line that quotes the text and asks for nothing

### Requirement: Only a hold that was shown is released
`run --accept <source>` SHALL release only what the source's last hold found, comparing licence texts whole. Anything else SHALL hold the source again, and `status` SHALL then show every reason. What was accepted SHALL stay accepted until a fetch succeeds, also when the attempt fails or is cut at the time cap.

#### Scenario: A licence and a drop
- **WHEN** a hold for a licence text is accepted and the fetch is then found far smaller than the last
- **THEN** the source is held again, what is published stays as it was, and `status` shows both reasons

#### Scenario: A column after a licence
- **WHEN** a hold for a licence text is accepted and a column that the shared tables use is then found gone
- **THEN** the source is held for the column

#### Scenario: Another text
- **WHEN** the licence text changed again after it was shown
- **THEN** accepting holds the source again and shows the later text

#### Scenario: A second text that differs
- **WHEN** a hold was for two new texts and one of them is another when it is accepted
- **THEN** the source is held again

#### Scenario: The network fails
- **WHEN** a hold is accepted and the fetch then fails or is cut at the time cap
- **THEN** the next attempt takes the accepted text and does not hold it
