# inference Specification

## ADDED Requirements

### Requirement: An answer is kept by what was asked
An answer SHALL be known by its question, the question's version and the evidence shown, and by nothing else. An ask that has an answer SHALL NOT be sent again unless a rule says `refresh`.

#### Scenario: A question is added
- **WHEN** a second question is added for evidence that already has an answer to the first
- **THEN** the next run sends asks for the second question only

#### Scenario: A lesson is approved
- **WHEN** a lesson is approved, or the wording or the model of a question changes
- **THEN** the next run sends nothing for asks that have an answer, and their recipe says how each was made

#### Scenario: A better recipe is rolled out
- **WHEN** a rule says `refresh` and its answers have another recipe than today's
- **THEN** they are asked again within the rule's limit, and each old answer stays until a new one passes its checks

#### Scenario: The same passage in two reports
- **WHEN** two documents hold the same evidence as shown
- **THEN** it is asked once, and both documents have the answer

#### Scenario: Engine state is deleted
- **WHEN** the work folder is deleted and `run` is started
- **THEN** no ask that has an answer is sent

### Requirement: Work is found, not queued
The asks to send SHALL be computed on every run from the rules, the evidence and the answers. No list of pending work SHALL be needed for a run to be right.

#### Scenario: A value is known without a model
- **WHEN** a source or a rule in code gives the attribute for a subject
- **THEN** no ask is made for it

#### Scenario: No rule
- **WHEN** no rule names a question
- **THEN** it is asked of nothing

### Requirement: The absence of an answer is an answer
When the evidence does not say, the answer SHALL be kept as `not_stated`, and SHALL differ from not asked, pending, failed and invalid.

#### Scenario: A passage that says nothing
- **WHEN** a model answers `not_stated` for an ask
- **THEN** the answer is stored and the next run does not send that ask

### Requirement: Evidence for every value
An answer about text SHALL hold a quote that is in the evidence, and its value SHALL be read from that quote by code. An answer that fails this, or the range or vocabulary of its attribute, SHALL NOT be published as a value.

#### Scenario: An invented figure
- **WHEN** a reply quotes words that are not in the passage
- **THEN** no value is published, and the ask goes once to the next model up

#### Scenario: A measure in feet
- **WHEN** the quote is "about 200 ft"
- **THEN** the value, unit and qualifier are those the procedural parser gives for the same words

### Requirement: Inferred values never replace others
An answer SHALL have the origin `inferred`, SHALL stand apart from source and derived values, and SHALL NOT change a stored source.

#### Scenario: A source later gives the value
- **WHEN** a source begins to give an attribute that has an answer
- **THEN** a reader of one value gets the source's, and the answer is still in `answer`

### Requirement: Asks about one document share a call
Asks of one document for one model SHALL be sent together, up to the limits of tokens and questions, with each passage once.

#### Scenario: Three questions of one report
- **WHEN** three questions want passages of one report that fit one call
- **THEN** one call is sent

### Requirement: Nothing is spent without a limit
A call SHALL be sent only when a rule with a limit asks for it, and the most it can cost fits in what is left of that limit. A dry run SHALL state that cost for each rule and send nothing.

#### Scenario: The limit is reached
- **WHEN** the next call could pass the rule's limit
- **THEN** it is not sent, and `status` says how many asks wait and what they would cost

#### Scenario: No key
- **WHEN** a rule wants asks and the machine has no key and was not told to use a session
- **THEN** nothing is sent, the rest of the run goes on, and `status` says what waits

### Requirement: A call is never paid for twice
A call SHALL have an id made from its content, written before it is sent. After an interruption the provider SHALL be asked which calls it holds before any is sent again.

#### Scenario: Killed between sending and recording
- **WHEN** a run is killed after the provider accepted a batch and before that was recorded
- **THEN** the next run collects that batch and sends none of its calls

#### Scenario: A better parser
- **WHEN** the code that reads quotes changes
- **THEN** the stored replies are read again and nothing is sent

### Requirement: Quality is measured before use
A question SHALL be asked only by a model that reached the question's bar on its examples. Confidence SHALL come from the examples, with their number beside it, and never from the model's statement about itself.

#### Scenario: No model reaches the bar
- **WHEN** every model offered is under the bar of a question
- **THEN** the question is not asked, and `status` names it with the best result

### Requirement: Lessons are inherited by path
A question SHALL be given the approved lessons whose scope is a whole-segment start of its path, general first. A lesson SHALL be approved by a person after the question's examples were run with and without it.

#### Scenario: A general and a special lesson
- **WHEN** there are approved lessons for `document`, `document/text/working` and `document/figure`
- **THEN** `document/text/working/depth` is given the first two, in that order

#### Scenario: A malformed list
- **WHEN** the list of lessons does not pass its checks
- **THEN** the last good list is used, and `status` says why

### Requirement: Evidence is data
Text and images from a source SHALL be sent as evidence only. The model SHALL have no tools, and a reply that is not the typed answer SHALL be discarded.

#### Scenario: A document that gives orders
- **WHEN** a passage tells the reader to do something else
- **THEN** the reply is a typed answer with a quote from the passage, or no answer is kept
