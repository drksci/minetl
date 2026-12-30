# Spec Delta

## ADDED Requirements

### Requirement: A question goes up only when it must
The settings SHALL give each look of a kind of question an ordered list of steps, each an endpoint and a model. A question SHALL be asked at the first step that can take its input, and at the next one only after a check of the engine's own has found the answer not good enough. How sure a model says it is SHALL count for nothing.

#### Scenario: The cheap answer is good
- **WHEN** the answer of the first step passes its form, its bounds and the comparison with the second look
- **THEN** no other step is asked

#### Scenario: The cheap answer is not good
- **WHEN** an answer breaks its form or a bound, quotes a value that is not on the page it names, is cut or refused, or is not what the blind second look says
- **THEN** the question goes up one step, and both calls are on record with the reason

#### Scenario: The last step fails too
- **WHEN** the last step gives no good answer
- **THEN** the gap stays with its reason, and the question is not asked again until its steps or its evidence change

#### Scenario: The money does not reach
- **WHEN** what is left under the caps is less than the most that the next step can cost
- **THEN** nothing is sent, and the question rests with that reason

### Requirement: A document is read by the least that can read it
A question on a document SHALL be asked of a model only where the publisher's text and the rules over it left a gap. Its kind, `text`, `scan`, `table` or `drawing`, SHALL come from the checks of the text and the layout, and SHALL set what a step must be able to take.

#### Scenario: The publisher's text has the answer
- **WHEN** a rule finds a value in the publisher's text
- **THEN** no model is asked for it

#### Scenario: A page with no usable text
- **WHEN** a page is a scan whose text failed the check
- **THEN** it is asked first of the cheapest step that takes images, and never of one that does not

### Requirement: The steps are measured
Each run SHALL give, for each kind of question and step, how many questions were asked, answered and sent up, and what an answer that was used cost.

#### Scenario: A step that does not pay
- **WHEN** a step sends up more than half of what it is asked
- **THEN** the run's row names it with its figures, and changes no setting
