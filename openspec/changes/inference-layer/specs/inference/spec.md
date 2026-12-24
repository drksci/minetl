# inference Specification

## ADDED Requirements

### Requirement: An answer is kept by what was asked and shown
An answer SHALL be known by its question, the question's version and exactly what was shown, and by nothing else. An ask with a recorded attempt SHALL NOT be sent again unless a rule says `refresh` and no attempt has today's recipe.

#### Scenario: An attribute is wanted later
- **WHEN** a question is added for evidence that another question was asked of
- **THEN** the next run sends the new question only

#### Scenario: A lesson, a wording or a model changes
- **WHEN** a question's recipe changes and no rule says `refresh`
- **THEN** the next run sends nothing for asks that have an attempt, failed ones included

#### Scenario: A title is corrected
- **WHEN** a document's title changes and its text does not
- **THEN** nothing is sent

#### Scenario: The same words in two reports
- **WHEN** two documents with different titles hold the same passage
- **THEN** it is asked once, and both documents have the answer

#### Scenario: Refresh fails
- **WHEN** a rule says `refresh` and the new reply fails its checks
- **THEN** the old answer stays, and the next run does not ask again

#### Scenario: Engine state is deleted
- **WHEN** the work folder is deleted and `run` is started
- **THEN** nothing with a published attempt is sent

### Requirement: Work is found, not queued
The asks to send SHALL be computed on every run from the rules, the evidence and the recorded attempts. A question that no rule names SHALL be asked of nothing.

#### Scenario: Stopped in the middle
- **WHEN** a run is killed after some replies were stored
- **THEN** the next run sends only what has no stored reply

#### Scenario: One passage spoils a call
- **WHEN** a reply for twenty passages is cut short
- **THEN** each passage is sent again by itself, and only one that fails by itself is recorded as failed

#### Scenario: Code has read it
- **WHEN** a producer in code has read from a passage all that a question gives
- **THEN** that passage is not sent for that question

#### Scenario: Only the second rule refreshes
- **WHEN** two rules want the same asks, only the later one says `refresh`, and the recipe has changed
- **THEN** the asks are sent once, for that rule

#### Scenario: A remark in a source table
- **WHEN** a rule names a question of remarks and a source has a column marked `infer`
- **THEN** its remarks are asked, and the answers belong to the record's site

#### Scenario: One row under two headings
- **WHEN** two documents hold the same passage, a question shows the passage before it, and those differ
- **THEN** there are two asks

### Requirement: An answer names its thing
Every value SHALL belong to a thing named by a quoted label, and values of one thing SHALL be joined by it. A thing SHALL be attached to a site only by a recorded method.

#### Scenario: Two shafts in a passage
- **WHEN** a passage reads "No. 2 shaft, 180 ft deep, and No. 3, 95 ft deep"
- **THEN** there are two things, and each depth and type belongs to its own

#### Scenario: No site matches
- **WHEN** no known site or working matches a label
- **THEN** the answer is published with its document and is attached to no site

### Requirement: The absence of an answer is recorded
When the evidence does not say, that SHALL be recorded as `not_stated`, apart from not asked, failed and invalid.

#### Scenario: A passage that says nothing
- **WHEN** a reply finds no thing in a passage
- **THEN** `not_stated` is recorded and the next run does not send that ask

### Requirement: Evidence for every value
An answer about text SHALL hold a quote found once, on whole words, in what was shown; a label MAY occur often and is the one nearest its value. A quantity SHALL be read from the quote by code, and its unit SHALL be quoted. A value that fails this, or its attribute's range or vocabulary, SHALL NOT be published.

#### Scenario: Part of a number
- **WHEN** the text says "95 ft deep" and the reply quotes "5 ft deep"
- **THEN** no value is published

#### Scenario: Thousands
- **WHEN** the quote is "1,200 feet deep"
- **THEN** the value is 365.76 m

#### Scenario: No unit
- **WHEN** the quote is "180 deep" and no quote gives a unit
- **THEN** no value is published

### Requirement: Inferred values never replace others
An answer SHALL have the origin `inferred` and SHALL stand apart from source and derived values.

#### Scenario: A source later gives the value
- **WHEN** a source begins to give a value that an answer gives
- **THEN** a reader of one value gets the source's, and the answer remains

### Requirement: No model speaks of access or safety
A question whose answer could be a term marked as judging access or safety SHALL be refused when the catalogue loads.

#### Scenario: Working status
- **WHEN** a question gives `working_status`, which has the term `ACCESSIBLE`
- **THEN** the load fails and names the question

### Requirement: Nothing is spent without a limit
A call SHALL be sent only for a rule with a limit, and only when its worst cost fits in what is left of that limit and of the month's. Testing models SHALL have a limit of its own. A dry run SHALL state the worst cost and send nothing.

#### Scenario: The month's limit is reached
- **WHEN** the worst cost of the next call is more than the month has left
- **THEN** no rule sends a call, and `status` says how many asks wait

#### Scenario: Calls that go at once
- **WHEN** two calls would each fit in what is left and both would not
- **THEN** one is sent

#### Scenario: Killed after sending
- **WHEN** a run is killed while a call is in progress
- **THEN** that call is counted at its worst cost, and its asks are sent by the next run

#### Scenario: No reply came
- **WHEN** a request ends without a reply
- **THEN** it is counted at its worst cost and is not sent again in that run

### Requirement: Replies are kept whole
Every reply SHALL be stored as received before it is read.

#### Scenario: A better parser
- **WHEN** the code that reads quotes changes
- **THEN** stored replies are read again and nothing is sent

### Requirement: Quality is measured before use
A question SHALL be asked only by a model that reached the bars of precision and recall on a test set that no wording, lesson or correction has used. Confidence SHALL be the lower bound measured there, published with the counts.

#### Scenario: No model reaches the bar
- **WHEN** every model offered is under a bar
- **THEN** the question is not asked, and `status` names it with the best result

### Requirement: Lessons follow the document's type
A question's wording SHALL hold the lessons in force for it, by document type, general first. A wording with new lessons SHALL be used only after it passed the bars on examples no lesson was tried on. A lesson SHALL NOT quote a document.

#### Scenario: An annual report
- **WHEN** there are lessons for `report`, `report/annual` and `plan`
- **THEN** the call for an annual report names its type, and the wording holds the first two for it, in that order

#### Scenario: A lesson that helps in practice only
- **WHEN** a wording with new lessons does better on the practice set and misses a bar on the test set
- **THEN** the old wording stays in force

#### Scenario: Struck out
- **WHEN** a person strikes out a lesson
- **THEN** it is dropped at once, and no old answer is asked again

### Requirement: Evidence is data
The model SHALL have no tools, and a reply that is not the typed answer SHALL be recorded as failed.

#### Scenario: A document that gives orders
- **WHEN** a passage tells the reader to do something else
- **THEN** the reply is a typed answer quoted from the passage, or no answer is kept
