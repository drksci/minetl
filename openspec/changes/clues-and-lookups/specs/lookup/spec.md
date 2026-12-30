# Spec Delta

## Purpose

How a value of the unify layer is found again: from a report number, a name, a place, a passage or a question to the
records and passages that it points to, with the reason for each and the way back to the publisher's own row or file.

## ADDED Requirements

### Requirement: A property declares how its values are found
A property of the vocabulary, and a kind of piece, SHALL declare the lookups by which its values are found: `exact`, `name`, `place`, `words` or `vector`. A relation SHALL be found by `exact` without declaring it. A vector lookup SHALL name its space, and a space that the vocabulary does not list SHALL be refused when the vocabulary is loaded.

#### Scenario: A lookup is added to a property
- **WHEN** a property gains a lookup, in the file or by an applied change
- **THEN** its values are found by that lookup after the next build, with no other file edited

#### Scenario: An unknown space
- **WHEN** a property names a vector space that the vocabulary does not list
- **THEN** the vocabulary does not load, and the message names the property and the space

### Requirement: An exact lookup never returns a near key
A lookup of kind `exact` SHALL return a record only when its key equals the key sought, after the key's own normal form.

#### Scenario: Two report numbers one apart
- **WHEN** report 1234 is sought and reports 1234 and 1235 both exist
- **THEN** only report 1234 is returned

### Requirement: A clue adds no information
Every row of `clue` SHALL name the statement that it is a view of, and SHALL hold nothing that the statement and the vocabulary do not determine.

#### Scenario: Built twice
- **WHEN** `clue` is built twice from the same statements and vocabulary
- **THEN** the second build writes no file

#### Scenario: A source is withdrawn
- **WHEN** a source is withdrawn
- **THEN** no clue of its statements is left

### Requirement: One operation finds related material
Finding the records that are one thing, the documents and other records tied to a thing, and the answers to a question SHALL be one operation: clues in, candidates out. Every candidate SHALL carry the lookup that found it, a score and a reason in words.

#### Scenario: A question
- **WHEN** a question names a report number, a site's name and a place
- **THEN** it is answered with candidates from each, each with its reason, and nothing is written to any table

#### Scenario: The same names, two callers
- **WHEN** a name is sought by a question and the same name is met in matching
- **THEN** both use one name key and find the same records

### Requirement: A similarity never joins
A candidate found only by `words` or by `vector` SHALL NOT become a link that is used. It SHALL be kept, where it is kept at all, as a link that is not used, with that reason. A link SHALL be used only by a method of the closed list, each of which rests on an `exact`, `name` or `place` candidate.

#### Scenario: Two passages that read alike
- **WHEN** a passage of one document is near in meaning to a site's description and nothing else ties them
- **THEN** no used link is made between the document and the site

#### Scenario: Weak clues that agree
- **WHEN** a name and a place of one record both point to the same site, within the mapping's distance
- **THEN** a link is made by the method that names that mix, with both reasons in its evidence

### Requirement: Vectors of two spaces are never compared
Every vector SHALL name its space. A lookup SHALL read the vectors of one space only, and SHALL refuse a vector of another.

#### Scenario: A new model
- **WHEN** a second model is set for passages
- **THEN** its vectors are a space of their own, and no result holds a nearness between the two

### Requirement: A reference that finds nothing is counted and tried again
A clue that finds no record SHALL stay as a link with no target. Such links SHALL be counted by the key space that each names, and SHALL be resolved by the first build after a source that holds the record is mapped, with nothing asked again.

#### Scenario: The source arrives later
- **WHEN** a record cites a report whose source is not mapped, and that source is mapped later
- **THEN** the next build ties the two, and the count for that key space falls by one

#### Scenario: What to map next
- **WHEN** the open references are listed
- **THEN** each key space is given with its count, and whether any source of the catalogue holds it

### Requirement: Everything leads back by one query
A statement, a piece, a vector, a clue and a link SHALL each lead, by one query over the published tables, to the publisher's row or file that it came from, with the words, the place in the file, what made each step and its version.

#### Scenario: A value read from a text
- **WHEN** a value was read by a reader from a publisher's text
- **THEN** the query gives the reader, the words it read, and the publisher's table, row and column

#### Scenario: A passage
- **WHEN** a passage is given to a reader of the data
- **THEN** the query gives its file's hash, its place in the file, and where the publisher offers the file

### Requirement: A model is shown what a lookup found
What a model is shown of documents SHALL be passages that a lookup found, whole, within a budget of tokens. It SHALL be told, as counts and ids and never as text, what was not shown, and SHALL be able to ask for more within the rule's budget. It SHALL never be shown a vector.

#### Scenario: A long report
- **WHEN** a question concerns a report of two hundred passages and the budget holds three
- **THEN** three are shown, and the rest are counted as matched and not shown, or not matched

#### Scenario: A quote from nowhere
- **WHEN** an answer quotes words that are in none of the passages shown
- **THEN** the answer is refused

#### Scenario: Nothing found
- **WHEN** an answer says that the documents do not state a value, and not every passage of them was shown
- **THEN** it is recorded as not found in what was shown, and the value is not recorded as unknown

### Requirement: Each lookup is measured
Every build SHALL publish, for each lookup, how often it finds what it should and how often it finds what it should not, against golden rows that are never edited to pass. A method SHALL be used only at its measured precision. A vector space SHALL be used only where it is measured to find what words miss.

#### Scenario: A hidden link
- **WHEN** a link that a publisher states is hidden and its record's name and place are looked up
- **THEN** whether the lookup found it is counted in that lookup's figure

#### Scenario: A lookup over its bound
- **WHEN** the share of answers that change when the whole document is shown is over the bound
- **THEN** that lookup is not trusted alone, and the figure says so

### Requirement: The free lookups need nothing else
`exact`, `name`, `place` and `words` SHALL work with no model, no network and no paid service.

#### Scenario: Offline
- **WHEN** a question is put with the network off
- **THEN** it is answered from the stored tables by those four lookups

### Requirement: No likeness is worded as a state of a site
No candidate, link, reason or card SHALL say or imply from a likeness that a site is open, safe or accessible.

#### Scenario: Ground that looks alike
- **WHEN** two places are near in a space of ground vectors
- **THEN** the reason says only that they looked alike from above in that year, by that publisher's vectors
